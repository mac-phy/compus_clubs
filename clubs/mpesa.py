# clubs/mpesa.py

import requests
import base64
from datetime import datetime
from django.conf import settings
import json

class MpesaAPI:
    """Handle M-Pesa Daraja API integration"""
    
    def __init__(self):
        # M-Pesa Credentials (we'll add these to settings later)
        self.consumer_key = getattr(settings, 'MPESA_CONSUMER_KEY', '')
        self.consumer_secret = getattr(settings, 'MPESA_CONSUMER_SECRET', '')
        self.passkey = getattr(settings, 'MPESA_PASSKEY', '')
        self.shortcode = getattr(settings, 'MPESA_SHORTCODE', '174379')
        
        # API URLs
        self.auth_url = 'https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials'
        self.stk_push_url = 'https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest'
        
    def get_access_token(self):
        """Get OAuth access token from Safaricom"""
        try:
            # Create authorization string
            auth_string = f"{self.consumer_key}:{self.consumer_secret}"
            auth_bytes = auth_string.encode('ascii')
            auth_base64 = base64.b64encode(auth_bytes).decode('ascii')
            
            headers = {
                'Authorization': f'Basic {auth_base64}'
            }
            
            response = requests.get(self.auth_url, headers=headers)
            response_data = response.json()
            
            return response_data.get('access_token')
        except Exception as e:
            print(f"Error getting access token: {e}")
            return None
    
    def generate_password(self):
        """Generate password for STK Push"""
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        password_string = f"{self.shortcode}{self.passkey}{timestamp}"
        password_bytes = password_string.encode('ascii')
        password_base64 = base64.b64encode(password_bytes).decode('ascii')
        
        return password_base64, timestamp
    
    def stk_push(self, phone_number, amount, account_reference, transaction_desc, callback_url):
        """Initiate STK Push payment request"""
        try:
            access_token = self.get_access_token()
            
            if not access_token:
                return {
                    'success': False,
                    'message': 'Failed to get access token'
                }
            
            password, timestamp = self.generate_password()
            
            headers = {
                'Authorization': f'Bearer {access_token}',
                'Content-Type': 'application/json'
            }
            
            payload = {
                'BusinessShortCode': self.shortcode,
                'Password': password,
                'Timestamp': timestamp,
                'TransactionType': 'CustomerPayBillOnline',
                'Amount': int(amount),
                'PartyA': phone_number,
                'PartyB': self.shortcode,
                'PhoneNumber': phone_number,
                'CallBackURL': callback_url,
                'AccountReference': account_reference,
                'TransactionDesc': transaction_desc
            }
            
            response = requests.post(
                self.stk_push_url,
                json=payload,
                headers=headers,
                timeout=30
            )
            
            response_data = response.json()
            
            if response_data.get('ResponseCode') == '0':
                return {
                    'success': True,
                    'message': response_data.get('CustomerMessage'),
                    'merchant_request_id': response_data.get('MerchantRequestID'),
                    'checkout_request_id': response_data.get('CheckoutRequestID')
                }
            else:
                return {
                    'success': False,
                    'message': response_data.get('ResponseDescription', 'Payment request failed')
                }
                
        except requests.exceptions.Timeout:
            return {
                'success': False,
                'message': 'Request timeout. Please try again.'
            }
        except Exception as e:
            print(f"STK Push Error: {e}")
            return {
                'success': False,
                'message': f'An error occurred: {str(e)}'
            }