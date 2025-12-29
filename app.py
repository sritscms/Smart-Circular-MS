import os
import io
import functools
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, redirect, url_for
from utils import (
    verify_firebase_token, get_user_role_from_sheet, 
    upload_circular, get_circulars, update_first_login_status,
    bulk_create_users, get_categories, add_category,
    is_circular_viewed, mark_circular_as_viewed
)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'dev_key')

# --- CONFIG ---
def get_firebase_config():
    return {
        "apiKey": os.getenv("FIREBASE_API_KEY"),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN"),
        "projectId": os.getenv("FIREBASE_PROJECT_ID"),
        "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET"),
        "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID"),
        "appId": os.getenv("FIREBASE_APP_ID")
    }

# --- DECORATOR ---
def token_required(f):
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith("Bearer "):
            return jsonify({'success': False, 'message': 'Missing or invalid authorization header'}), 401
        
        token = auth_header.split(" ")[1]
        decoded_token = verify_firebase_token(token)
        if not decoded_token:
            return jsonify({'success': False, 'message': 'Invalid or expired token'}), 401
            
        request.user = decoded_token
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Decorator that enforces admin role. Must be used after @token_required."""
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        # Token already verified by @token_required
        user = get_user_role_from_sheet(request.user['email'])
        if not user:
            return jsonify({'success': False, 'message': 'User not found in registry'}), 403
        
        if user['role'] != 'Admin':
            return jsonify({'success': False, 'message': 'Admin access required'}), 403
        
        request.user_info = user  # Make full user info available to the endpoint
        return f(*args, **kwargs)
    return decorated_function

# --- PAGES ---
@app.route('/')
def index(): return redirect(url_for('login'))

@app.route('/login')
def login(): return render_template('login.html', firebase_config=get_firebase_config())

@app.route('/force-change-password')
def force_change_password(): return render_template('change_password.html', firebase_config=get_firebase_config())

@app.route('/dashboard')
def dashboard(): return render_template('dashboard.html')

@app.route('/admin/upload')
def upload_page(): return render_template('upload.html')

@app.route('/admin/users')
def bulk_users_page(): return render_template('bulk_users.html')

@app.route('/admin/categories')
def categories_page(): return render_template('categories.html')

# --- API ---
@app.route('/api/auth_login', methods=['POST'])
def auth_login():
    data = request.json
    decoded = verify_firebase_token(data.get('idToken'))
    if not decoded:
        return jsonify({'success': False, 'message': 'Invalid or expired token'}), 401
    
    try:
        user_info = get_user_role_from_sheet(decoded['email'])
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Server authentication error"
        }), 500

    if not user_info:
        return jsonify({'success': False, 'message': 'User not authorized'}), 403
    
    return jsonify({
        'success': True, 
        'role': user_info['role'],
        'first_login': user_info.get('first_login', False)
    })

@app.route('/api/confirm_password_change', methods=['POST'])
@token_required
def confirm_password_change():
    """
    Updates the FirstLogin flag to FALSE in Google Sheets.
    This MUST be called BEFORE Firebase updatePassword() to avoid token invalidation issues.
    """
    try:
        email = request.user['email']
        success = update_first_login_status(email, False)
        
        if success:
            return jsonify({'success': True, 'message': 'Password change confirmed'})
        else:
            return jsonify({'success': False, 'message': 'Failed to update status'}), 500
            
    except Exception:
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/api/circulars', methods=['GET'])
@token_required
def api_circulars():
    """
    Phase 8: Fetches circulars with strict RBAC filtering based on user's role/dept/year.
    Enhanced with target_roles filtering and is_viewed tracking.
    Always fetches fresh user info from Google Sheets (single source of truth).
    """
    user = get_user_role_from_sheet(request.user['email'])
    
    if not user:
        return jsonify({'success': False, 'message': 'User not found in registry'}), 403
    
    user_email = request.user['email']
    user_role = user['role']
    
    # Fetch circulars with existing RBAC filtering (dept/year)
    circulars = get_circulars(user_role, user['department'], user['year'])
    
    # Phase 8: Apply target_roles filtering + add is_viewed field
    filtered_circulars = []
    
    for circular in circulars:
        # Get target_roles (default to ["Student", "Faculty"] for backward compatibility)
        target_roles = circular.get('target_roles', ["Student", "Faculty"])
        
        # Normalize target_roles for case-insensitive comparison
        normalized_roles = [role.capitalize() for role in target_roles]
        
        # Role-based filtering
        should_include = False
        
        if user_role == 'Admin':
            # Admin sees all circulars
            should_include = True
        elif user_role == 'Faculty':
            # Faculty sees circulars targeting Faculty OR Student
            should_include = 'Faculty' in normalized_roles or 'Student' in normalized_roles
        elif user_role == 'Student':
            # Student sees only circulars targeting Student
            should_include = 'Student' in normalized_roles
        
        if should_include:
            # Add is_viewed field
            circular_id = circular.get('id', '')
            circular['is_viewed'] = is_circular_viewed(circular_id, user_email) if circular_id else False
            filtered_circulars.append(circular)
    
    return jsonify({'circulars': filtered_circulars})

@app.route('/api/circular/view', methods=['POST'])
@token_required
def mark_circular_viewed():
    """
    Phase 8: Marks a circular as viewed by the logged-in user.
    
    Request body: { "circular_id": "string" }
    Returns: { "success": bool, "message": str }
    
    Security:
    - Protected by token_required
    - Uses email from Firebase token
    - Prevents duplicate entries
    """
    try:
        data = request.get_json()
        
        if not data or 'circular_id' not in data:
            return jsonify({'success': False, 'message': 'circular_id is required'}), 400
        
        circular_id = data.get('circular_id', '').strip()
        
        if not circular_id:
            return jsonify({'success': False, 'message': 'circular_id cannot be empty'}), 400
        
        user_email = request.user['email']
        
        # Mark as viewed (handles duplicates internally)
        success = mark_circular_as_viewed(circular_id, user_email)
        
        if success:
            return jsonify({'success': True, 'message': 'Circular marked as viewed'})
        else:
            return jsonify({'success': False, 'message': 'Failed to mark circular as viewed'}), 500
            
    except Exception as e:
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/api/categories', methods=['GET'])
def api_categories():
    """
    Returns available circular categories.
    Public endpoint (no auth required) for form dropdowns.
    Note: Actual upload is protected by admin_required.
    """
    return jsonify(get_categories())

@app.route('/api/admin/upload', methods=['POST'])
@token_required
@admin_required
def handle_upload():
    """
    Phase 8: Admin circular upload with target_roles support.
    
    Accepts:
    - file: PDF file (required)
    - title: Circular title (required)
    - category: Category name (required)
    - academicYear: Academic year (required)
    - targetDept: Target department (optional, defaults to "All")
    - targetYear: Target year (optional, defaults to "All")
    - target_roles: Comma-separated or array (optional, defaults to ["Student", "Faculty"])
    
    Validation:
    - Normalizes role names (capitalize)
    - Removes duplicates
    - Rejects invalid roles
    """
    # user_info already verified by @admin_required and available in request.user_info
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No file provided'}), 400
    
    try:
        # Extract and validate target_roles
        target_roles_raw = request.form.get('target_roles', '')
        target_roles = parse_and_validate_target_roles(target_roles_raw)
        
        upload_circular(
            request.files['file'],
            request.form.get('title'),
            request.form.get('category'),
            request.form.get('academicYear'),
            request.form.get('targetDept', 'All'),
            request.form.get('targetYear', 'All'),
            request.user['email'],
            target_roles=target_roles
        )
        
        return jsonify({
            'success': True, 
            'message': 'Circular uploaded successfully',
            'target_roles': target_roles
        })
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception:
        return jsonify({'success': False, 'message': 'Upload failed. Please try again.'}), 500


def parse_and_validate_target_roles(target_roles_input):
    """
    Phase 8: Helper function to parse and validate target_roles.
    
    Accepts:
    - Empty string -> ["Student", "Faculty"]
    - Comma-separated string: "Student,Faculty" -> ["Student", "Faculty"]
    - Array-like string: ["Student", "Faculty"] -> ["Student", "Faculty"]
    
    Validation:
    - Normalizes to Title Case
    - Removes duplicates
    - Only allows "Student" and "Faculty"
    
    Returns: List of valid roles
    """
    VALID_ROLES = {'Student', 'Faculty'}
    
    # If empty or None, return default
    if not target_roles_input or not target_roles_input.strip():
        return ["Student", "Faculty"]
    
    # Parse input
    roles = []
    
    # Handle comma-separated string
    if ',' in target_roles_input:
        roles = [r.strip() for r in target_roles_input.split(',')]
    # Handle array-like string (from JSON or similar)
    elif '[' in target_roles_input and ']' in target_roles_input:
        # Clean up array notation and extract values
        cleaned = target_roles_input.replace('[', '').replace(']', '').replace('"', '').replace("'", '')
        roles = [r.strip() for r in cleaned.split(',')]
    else:
        # Single value
        roles = [target_roles_input.strip()]
    
    # Normalize and validate
    normalized_roles = []
    for role in roles:
        if role:  # Skip empty strings
            # Capitalize first letter, lowercase rest
            normalized = role.strip().capitalize()
            
            if normalized not in VALID_ROLES:
                raise ValueError(f"Invalid role: '{role}'. Allowed values are: Student, Faculty")
            
            if normalized not in normalized_roles:  # Remove duplicates
                normalized_roles.append(normalized)
    
    # If all roles were invalid/empty, return default
    if not normalized_roles:
        return ["Student", "Faculty"]
    
    return normalized_roles
    
# [In app.py]

# Add this new route under API ROUTES
@app.route('/api/me', methods=['GET'])
@token_required
def api_me():
    """
    Single Source of Truth.
    Returns the user's current status directly from the Google Sheet.
    """
    email = request.user['email']
    user_info = get_user_role_from_sheet(email)
    
    if not user_info:
        return jsonify({'success': False, 'message': 'User not found in registry'}), 403

    return jsonify({
        'email': user_info['email'],
        'role': user_info['role'],
        'department': user_info['department'],
        'year': user_info['year'],
        'first_login': user_info['first_login']
    })

@app.route('/api/admin/bulk_users', methods=['POST'])
@token_required
@admin_required
def handle_bulk_users():
    """
    Phase 3: Hardened bulk user creation endpoint.
    Phase 7: Improved error handling.
    Returns detailed row-by-row results with status codes.
    """
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No CSV file provided'}), 400
    
    try:
        file = request.files['file']
        results = bulk_create_users(file.stream)
        
        # Calculate summary statistics
        success_count = sum(1 for r in results if r['status'] == 'SUCCESS')
        skipped_count = sum(1 for r in results if r['status'] == 'SKIPPED')
        failed_count = sum(1 for r in results if r['status'] == 'FAILED')
        
        return jsonify({
            'success': True,
            'summary': {
                'total': len(results),
                'success': success_count,
                'skipped': skipped_count,
                'failed': failed_count
            },
            'results': results
        })
    except Exception:
        return jsonify({'success': False, 'message': 'Bulk user processing failed. Please check your CSV format.'}), 500

@app.route('/api/admin/categories', methods=['POST'])
@token_required
@admin_required
def handle_add_category():
    """
    Phase 5: Admin-only endpoint to add a new category.
    
    Request body: { "category": "Category Name" }
    Returns: { "success": bool, "message": str }
    """
    data = request.get_json()
    
    if not data or 'category' not in data:
        return jsonify({'success': False, 'message': 'Category name is required'}), 400
    
    category_name = data.get('category', '').strip()
    
    if not category_name:
        return jsonify({'success': False, 'message': 'Category name cannot be empty'}), 400
    
    # Add category with validation
    success, message = add_category(category_name)
    
    if success:
        return jsonify({'success': True, 'message': message})
    else:
        return jsonify({'success': False, 'message': message}), 400

# --- VERCEL SERVERLESS EXPORT ---
# Vercel requires the app to be exposed as 'app' or 'application'
application = app

if __name__ == '__main__':
    # Production-safe: debug mode from environment variable
    debug_mode = os.getenv('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(debug=debug_mode)
