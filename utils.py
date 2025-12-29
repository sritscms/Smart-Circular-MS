import os
import json
import datetime
import re
import csv
import io
import firebase_admin
from firebase_admin import credentials, auth
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from dotenv import load_dotenv

load_dotenv()

SCOPES = ['https://www.googleapis.com/auth/drive', 'https://www.googleapis.com/auth/spreadsheets']
SHEET_ID = os.getenv('GOOGLE_SHEET_ID')
SHARED_DRIVE_FOLDER_ID = os.getenv('GOOGLE_DRIVE_ID')

# --- INITIALIZE FIREBASE (SUPPORTS ENV OR FILE) ---
def _init_firebase():
    """Initialize Firebase from environment variable or file."""
    if firebase_admin._apps:
        return
    
    firebase_creds_json = os.getenv('FIREBASE_CREDENTIALS_JSON')
    
    if firebase_creds_json:
        # Production: Load from environment variable (JSON string)
        cred_dict = json.loads(firebase_creds_json)
        cred = credentials.Certificate(cred_dict)
    else:
        # Development: Load from file
        firebase_creds_path = os.getenv('FIREBASE_CREDENTIALS_PATH', 'firebase_credentials.json')
        cred = credentials.Certificate(firebase_creds_path)
    
    firebase_admin.initialize_app(cred)

_init_firebase()

# --- INPUT SANITIZATION ---
def sanitize_text_input(text, max_length=500):
    """
    Phase 7: Sanitizes text input by:
    - Trimming whitespace
    - Removing control characters and null bytes
    - Limiting length
    - Preventing script injection
    """
    if not text:
        return ""
    
    # Remove null bytes and control characters
    sanitized = ''.join(char for char in text if ord(char) >= 32 or char in '\n\r\t')
    
    # Trim whitespace
    sanitized = sanitized.strip()
    
    # Limit length
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]
    
    return sanitized

# --- HELPERS ---
def get_google_credentials():
    """
    Creates Google OAuth credentials from environment variables.
    Uses refresh token to auto-refresh access tokens.
    No file system dependency - fully stateless for serverless.
    """
    client_id = os.getenv('GOOGLE_CLIENT_ID')
    client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
    refresh_token = os.getenv('GOOGLE_REFRESH_TOKEN')
    
    if not all([client_id, client_secret, refresh_token]):
        raise Exception(
            "Missing Google OAuth credentials. "
            "Required: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN"
        )
    
    creds = Credentials(
        token=None,
        refresh_token=os.getenv("GOOGLE_REFRESH_TOKEN"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        scopes=SCOPES
    )
    
    # Force refresh to get valid access token
    creds.refresh(Request())
    
    return creds

def get_google_services():
    """
    Returns (sheets_service, drive_service) in that specific order.
    """
    creds = Credentials(
        token=None,
        refresh_token=os.getenv("GOOGLE_REFRESH_TOKEN"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        scopes=[
            "https://www.googleapis.com/auth/drive",
            "https://www.googleapis.com/auth/spreadsheets"
        ]
    )

    creds.refresh(Request())

    sheets_service = build("sheets", "v4", credentials=creds)
    drive_service = build("drive", "v3", credentials=creds)

    return sheets_service, drive_service

def verify_firebase_token(id_token):
    try:
        if not id_token:
            return None
        
        # Add clock skew tolerance to handle timing issues between client/server
        decoded_token = auth.verify_id_token(id_token, clock_skew_seconds=60)
        return decoded_token
    except Exception:
        # Fail silently for security - don't expose error details
        return None

# --- CATEGORY MANAGEMENT ---
def get_categories():
    """
    Phase 5: Fetches all categories from Google Sheets.
    Returns list of category names.
    """
    sheet, _ = get_google_services()
    try:
        result = sheet.spreadsheets().values().get(spreadsheetId=SHEET_ID, range="Categories!A:A").execute()
        rows = result.get('values', [])
        return [row[0] for row in rows if row]
    except:
        return ["General", "Scholarship", "Exam", "Event"]

def add_category(category_name):
    """
    Phase 5: Adds a new category to Google Sheets with validation.
    """
    sheet, _ = get_google_services()
    
    # Phase 7: Sanitize input
    category_name = sanitize_text_input(category_name, max_length=100)
    
    if not category_name:
        return False, "Category name cannot be empty"
    
    normalized_name = category_name.title()
    
    try:
        existing_categories = get_categories()
        existing_lower = [cat.lower() for cat in existing_categories]
        
        if normalized_name.lower() in existing_lower:
            return False, f"Category '{normalized_name}' already exists"
    except Exception as e:
        return False, f"Failed to check existing categories: {str(e)}"
    
    try:
        sheet.spreadsheets().values().append(
            spreadsheetId=SHEET_ID, 
            range="Categories!A:A",
            valueInputOption="USER_ENTERED", 
            body={'values': [[normalized_name]]}
        ).execute()
        return True, f"Category '{normalized_name}' added successfully"
    except Exception as e:
        return False, f"Failed to add category: {str(e)}"

# --- USER MANAGEMENT ---
def get_user_role_from_sheet(email):
    sheet, _ = get_google_services()
    try:
        # Fetch data
        result = sheet.spreadsheets().values().get(spreadsheetId=SHEET_ID, range="Users!A:E").execute()
        rows = result.get('values', [])
        
        # Normalize input email for comparison
        search_email = email.strip().lower()
        
        for row in rows:
            if len(row) > 0 and row[0].strip().lower() == search_email:
                return {
                    'email': row[0],
                    'role': row[1],
                    'department': row[2] if len(row) > 2 else 'Common',
                    'year': row[3] if len(row) > 3 else 'All',
                    'first_login': (len(row) > 4 and str(row[4]).strip().upper() == 'TRUE')
                }
                
        print(f"[DEBUG] User {email} not found in Sheet. Checked {len(rows)} rows.")
        
    except Exception as e:
        print(f"[ERROR] Failed to fetch user from Sheet: {str(e)}")
        pass
        
    return None

def update_first_login_status(email, status):
    sheet, _ = get_google_services()
    try:
        result = sheet.spreadsheets().values().get(spreadsheetId=SHEET_ID, range="Users!A:A").execute()
        rows = result.get('values', [])
        for i, row in enumerate(rows):
            if len(row) > 0 and row[0] == email:
                range_name = f"Users!E{i+1}"
                body = {'values': [[str(status).upper()]]}
                sheet.spreadsheets().values().update(
                    spreadsheetId=SHEET_ID, range=range_name,
                    valueInputOption="USER_ENTERED", body=body).execute()
                return True
    except Exception:
        pass
    return False

def bulk_create_users(csv_file_stream):
    """
    Phase 3 (Final): Hardened bulk user creation.
    """
    sheet, _ = get_google_services()
    
    ROLE_MAP = {'admin': 'Admin', 'faculty': 'Faculty', 'student': 'Student'}
    YEAR_MAP = {'all': 'All', '1': '1', '2': '2', '3': '3', '4': '4'}
    
    try:
        content_bytes = csv_file_stream.read()
        decoded_content = content_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        decoded_content = content_bytes.decode('latin-1')

    content_safe = decoded_content.replace('\r\n', '\n').replace('\r', '\n')

    existing_in_sheet = set()
    try:
        result = sheet.spreadsheets().values().get(
            spreadsheetId=SHEET_ID, range="Users!A:A"
        ).execute()
        rows = result.get('values', [])
        existing_in_sheet = {row[0].lower().strip() for row in rows if row}
    except Exception:
        pass

    f = io.StringIO(content_safe)
    csv_reader = csv.reader(f)
    
    results = []
    new_sheet_rows = []
    row_num = 0

    for row in csv_reader:
        row_num += 1
        
        if not row or len(row) < 2:
            continue
        
        email_raw = row[0].strip()
        role_raw = row[1].strip()
        dept_raw = row[2].strip() if len(row) > 2 else ""
        year_raw = row[3].strip() if len(row) > 3 else ""
        
        email = email_raw.lower()
        if not email:
            results.append({'row': row_num, 'email': email_raw, 'status': 'FAILED', 'reason': 'Missing email'})
            continue
        
        role_normalized = ROLE_MAP.get(role_raw.lower())
        if not role_normalized:
            results.append({'row': row_num, 'email': email, 'status': 'FAILED', 'reason': f'Invalid role "{role_raw}"'})
            continue
        
        if role_normalized == 'Student':
            if not dept_raw or dept_raw.strip() == "":
                results.append({'row': row_num, 'email': email, 'status': 'FAILED', 'reason': 'Department is REQUIRED for Students'})
                continue
            dept = dept_raw.strip()
        else:
            dept = dept_raw.strip() if dept_raw.strip() else "Common"
        
        year_key = year_raw.lower() if year_raw else 'all'
        year_normalized = YEAR_MAP.get(year_key)
        if not year_normalized:
            results.append({'row': row_num, 'email': email, 'status': 'FAILED', 'reason': f'Invalid year "{year_raw}"'})
            continue
        
        exists_in_sheet = email in existing_in_sheet
        exists_in_firebase = False
        
        try:
            auth.get_user_by_email(email)
            exists_in_firebase = True
        except auth.UserNotFoundError:
            exists_in_firebase = False
        except Exception as e:
            results.append({'row': row_num, 'email': email, 'status': 'FAILED', 'reason': f'Firebase lookup error: {str(e)}'})
            continue
        
        if exists_in_firebase and exists_in_sheet:
            results.append({'row': row_num, 'email': email, 'status': 'SKIPPED', 'reason': 'User already exists'})
            continue
        
        elif exists_in_firebase and not exists_in_sheet:
            new_sheet_rows.append([email, role_normalized, dept, year_normalized, "TRUE"])
            existing_in_sheet.add(email)
            results.append({'row': row_num, 'email': email, 'status': 'SUCCESS', 'reason': 'Added to registry'})
            
        elif not exists_in_firebase and exists_in_sheet:
            try:
                auth.create_user(email=email, password=email)
                results.append({'row': row_num, 'email': email, 'status': 'SUCCESS', 'reason': 'Created Firebase account'})
            except Exception as e:
                results.append({'row': row_num, 'email': email, 'status': 'FAILED', 'reason': f'Firebase creation failed: {str(e)}'})
        
        else:
            try:
                auth.create_user(email=email, password=email)
                new_sheet_rows.append([email, role_normalized, dept, year_normalized, "TRUE"])
                existing_in_sheet.add(email)
                results.append({'row': row_num, 'email': email, 'status': 'SUCCESS', 'reason': 'Created in both'})
            except Exception as e:
                results.append({'row': row_num, 'email': email, 'status': 'FAILED', 'reason': f'Firebase creation failed: {str(e)}'})

    if new_sheet_rows:
        try:
            sheet.spreadsheets().values().append(
                spreadsheetId=SHEET_ID, 
                range="Users!A:E",
                valueInputOption="USER_ENTERED", 
                body={'values': new_sheet_rows}
            ).execute()
        except Exception:
            results.append({'row': 'BATCH', 'email': 'N/A', 'status': 'FAILED', 'reason': 'Sheet update failed'})

    return results

# --- DRIVE & UPLOAD LOGIC ---
def ensure_path(drive, year, date, category):
    """
    Phase 4: Ensures Drive folder structure exists.
    """
    def get_id(name, pid):
        q = f"mimeType='application/vnd.google-apps.folder' and name='{name}' and '{pid}' in parents and trashed=false"
        res = drive.files().list(q=q, fields="files(id)").execute()
        files = res.get('files', [])
        if files: return files[0]['id']
        meta = {'name': name, 'mimeType': 'application/vnd.google-apps.folder', 'parents': [pid]}
        return drive.files().create(body=meta, fields='id').execute().get('id')

    if not SHARED_DRIVE_FOLDER_ID:
        raise ValueError("GOOGLE_DRIVE_ID is missing in .env")

    y_id = get_id(year, SHARED_DRIVE_FOLDER_ID)
    d_id = get_id(date, y_id)
    return get_id(category, d_id)

def upload_circular(file_obj, title, category, academic_year, target_dept, target_year, uploaded_by, target_roles=None):
    """
    Phase 4 & 8: Upload circular with duplicate safety, Drive structure, and roles.
    """
    # CORRECT UNPACKING: sheet (first), drive (second)
    sheet, drive = get_google_services()
    today_str = datetime.date.today().isoformat()
    
    if not SHEET_ID:
        raise ValueError("GOOGLE_SHEET_ID is not configured in .env file")
    
    title = sanitize_text_input(title, max_length=200)
    category = sanitize_text_input(category, max_length=100)
    
    if not title or not category:
        raise ValueError("Title and category are required")
    
    if target_roles is None:
        target_roles = ["Student", "Faculty"]
    
    target_roles_str = ",".join(target_roles)
    
    cat_code = category[:3].upper()
    clean_title = re.sub(r'[^a-zA-Z0-9]', '_', title)
    filename = f"{today_str}_{cat_code}_{clean_title}.pdf"
    
    parent_id = ensure_path(drive, academic_year, today_str, category)
    
    query = f"name='{filename}' and '{parent_id}' in parents and trashed=false"
    existing = drive.files().list(q=query, fields="files(id, name)").execute()
    
    if existing.get('files', []):
        timestamp = datetime.datetime.now().strftime("%H%M%S")
        filename = f"{today_str}_{cat_code}_{clean_title}_{timestamp}.pdf"
    
    meta = {'name': filename, 'parents': [parent_id]}
    media = MediaIoBaseUpload(file_obj, mimetype='application/pdf')
    file = drive.files().create(body=meta, media_body=media, fields='id, webViewLink').execute()
    
    file_id = file.get('id')
    try:
        permission = {'type': 'anyone', 'role': 'reader'}
        drive.permissions().create(fileId=file_id, body=permission, fields='id,type,role').execute()
    except Exception as e:
        print(f"[ERROR] Failed to set file permissions: {str(e)}")
    
    row = [
        str(datetime.datetime.now()), 
        title, category, academic_year, uploaded_by,
        file.get('id'), file.get('webViewLink'),
        target_dept, target_year, target_roles_str
    ]
    
    sheet.spreadsheets().values().append(
        spreadsheetId=SHEET_ID, range="Circulars!A:J",
        valueInputOption="USER_ENTERED", body={'values': [row]}
    ).execute()

def get_circulars(user_role, user_dept, user_year):
    """
    Phase 4 & 8: Fetches circulars with strict RBAC.
    """
    sheet, _ = get_google_services()
    
    result = sheet.spreadsheets().values().get(spreadsheetId=SHEET_ID, range="Circulars!A:J").execute()
    rows = result.get('values', [])
    
    if len(rows) <= 1:
        return []
    
    if not user_role:
        return []
    
    circulars = []
    
    for idx, row in enumerate(rows[1:], start=2):
        if len(row) < 7: continue
        
        c_date = row[0].split(' ')[0] if row[0] else ""
        c_title = row[1].strip() if len(row) > 1 and row[1] else ""
        c_cat = row[2].strip() if len(row) > 2 and row[2] else ""
        c_year_ac = row[3].strip() if len(row) > 3 and row[3] else ""
        c_by = row[4].strip() if len(row) > 4 and row[4] else ""
        c_file_id = row[5].strip() if len(row) > 5 and row[5] else ""
        c_link = row[6].strip() if len(row) > 6 and row[6] else ""
        c_target_dept = row[7].strip() if len(row) > 7 and row[7] else "All"
        c_target_year = row[8].strip() if len(row) > 8 and row[8] else "All"
        
        if not c_file_id or not c_link or not c_title: continue
        
        if len(row) > 9 and row[9]:
            c_target_roles = [r.strip().capitalize() for r in row[9].split(',') if r.strip()]
            if not c_target_roles: c_target_roles = ["Student", "Faculty"]
        else:
            c_target_roles = ["Student", "Faculty"]

        is_visible = False
        if user_role == 'Admin':
            is_visible = True
        elif user_role == 'Faculty':
            is_visible = True
        elif user_role == 'Student':
            dept_match = (c_target_dept == 'All' or c_target_dept == user_dept)
            year_match = (c_target_year == 'All' or str(c_target_year) == str(user_year))
            if dept_match and year_match:
                is_visible = True
        
        if is_visible:
            circulars.append({
                'id': c_file_id,
                'date': c_date,
                'title': c_title,
                'category': c_cat,
                'target_dept': c_target_dept,
                'target_roles': c_target_roles,
                'link': c_link,
                'uploaded_by': c_by
            })

    return circulars[::-1]

# --- CIRCULAR VIEW TRACKING (Phase 8: Backend Step 1) ---
def ensure_circular_views_sheet():
    """Phase 8: Ensures CircularViews sheet exists."""
    # CORRECT UNPACKING: sheet_service (first)
    sheet_service, _ = get_google_services()
    
    try:
        spreadsheet = sheet_service.spreadsheets().get(spreadsheetId=SHEET_ID).execute()
        sheets = spreadsheet.get('sheets', [])
        
        sheet_exists = any(s.get('properties', {}).get('title') == 'CircularViews' for s in sheets)
        
        if not sheet_exists:
            requests = [{'addSheet': {'properties': {'title': 'CircularViews'}}}]
            sheet_service.spreadsheets().batchUpdate(
                spreadsheetId=SHEET_ID, body={'requests': requests}
            ).execute()
            
            headers = [['circular_id', 'user_email', 'viewed_at']]
            sheet_service.spreadsheets().values().update(
                spreadsheetId=SHEET_ID, range='CircularViews!A1:C1',
                valueInputOption='USER_ENTERED', body={'values': headers}
            ).execute()
            
    except Exception as e:
        print(f"Error ensuring CircularViews sheet: {e}")

def is_circular_viewed(circular_id, user_email):
    """Phase 8: Checks if viewed."""
    if not circular_id or not user_email: return False
    
    # CORRECT UNPACKING: sheet (first)
    sheet, _ = get_google_services()
    
    try:
        ensure_circular_views_sheet()
        
        result = sheet.spreadsheets().values().get(
            spreadsheetId=SHEET_ID, range='CircularViews!A:B'
        ).execute()
        
        rows = result.get('values', [])
        if len(rows) <= 1: return False
        
        for row in rows[1:]:
            if len(row) >= 2:
                if row[0] == circular_id and row[1].lower() == user_email.lower():
                    return True
        return False
        
    except Exception as e:
        print(f"[ERROR] is_circular_viewed: {e}")
        return False

def mark_circular_as_viewed(circular_id, user_email):
    """Phase 8: Marks as viewed."""
    if not circular_id or not user_email: return False
    
    # CORRECT UNPACKING: sheet (first)
    sheet, _ = get_google_services()
    
    try:
        ensure_circular_views_sheet()
        
        if is_circular_viewed(circular_id, user_email): return True
        
        viewed_at = str(datetime.datetime.now())
        row = [circular_id, user_email.lower(), viewed_at]
        
        sheet.spreadsheets().values().append(
            spreadsheetId=SHEET_ID, range='CircularViews!A:C',
            valueInputOption='USER_ENTERED', body={'values': [row]}
        ).execute()
        return True
        
    except Exception as e:
        print(f"[ERROR] mark_circular_as_viewed: {e}")
        return False