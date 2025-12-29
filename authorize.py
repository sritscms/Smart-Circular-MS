"""
Google OAuth Refresh Token Generator

This script generates a REFRESH TOKEN for Google OAuth.
Run this ONCE locally to get your refresh token, then store it in environment variables.

Usage:
1. Place your credentials.json (OAuth 2.0 Client ID) in this directory
2. Run: python authorize.py
3. Complete the browser authentication
4. Copy the printed GOOGLE_REFRESH_TOKEN value to your .env file
5. Delete token.json after copying the refresh token

IMPORTANT: 
- This script is for initial setup only
- Never commit credentials.json or token.json to git
- Store the refresh token securely in environment variables
"""

import os
import json
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

SCOPES = [
    'https://www.googleapis.com/auth/drive',
    'https://www.googleapis.com/auth/spreadsheets'
]

def main():
    creds = None
    
    # Check for existing token
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    
    # If no valid credentials, initiate OAuth flow
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists('credentials.json'):
                print("ERROR: credentials.json not found!")
                print("Download OAuth 2.0 Client ID from Google Cloud Console")
                return
            
            flow = InstalledAppFlow.from_client_secrets_file(
                'credentials.json', 
                SCOPES,
                redirect_uri='urn:ietf:wg:oauth:2.0:oob'
            )
            # Request offline access to get refresh token
            creds = flow.run_local_server(
                port=0,
                access_type='offline',
                prompt='consent'
            )
        
        # Save token for reference
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
    
    # Extract and display credentials for .env
    print("\n" + "=" * 60)
    print("SUCCESS! Copy these values to your .env file:")
    print("=" * 60)
    
    # Load credentials.json to get client_id and client_secret
    with open('credentials.json', 'r') as f:
        client_config = json.load(f)
        installed = client_config.get('installed', client_config.get('web', {}))
        client_id = installed.get('client_id', '')
        client_secret = installed.get('client_secret', '')
    
    print(f"\nGOOGLE_CLIENT_ID={client_id}")
    print(f"GOOGLE_CLIENT_SECRET={client_secret}")
    print(f"GOOGLE_REFRESH_TOKEN={creds.refresh_token}")
    
    print("\n" + "=" * 60)
    print("IMPORTANT: Delete token.json after copying these values!")
    print("Never commit token.json or credentials.json to git.")
    print("=" * 60)

if __name__ == '__main__':
    main()
