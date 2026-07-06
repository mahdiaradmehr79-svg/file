import logging
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS
import firebase_admin
from firebase_admin import credentials, firestore, storage
import uuid
import os
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)

CORS(app, resources={
    r"/api/*": {
        "origins": [
            "http://localhost:3000", "http://127.0.0.1:3000",
            "http://localhost:5000", "http://127.0.0.1:5000",
            "http://localhost:5500", "http://127.0.0.1:5500",  # VSCode Live Server
            "http://localhost:8000", "http://127.0.0.1:8000",  # python -m http.server
            "https://*.vercel.app"
        ],
        "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "Authorization"]
    }
})

logging.basicConfig(level=logging.INFO)

try:
    if os.getenv('FIREBASE_PRIVATE_KEY'):
        cred_dict = {
            "type": os.getenv("FIREBASE_TYPE"),
            "project_id": os.getenv("FIREBASE_PROJECT_ID"),
            "private_key_id": os.getenv("FIREBASE_PRIVATE_KEY_ID"),
            "private_key": os.getenv("FIREBASE_PRIVATE_KEY").replace('\\n', '\n'),
            "client_email": os.getenv("FIREBASE_CLIENT_EMAIL"),
            "client_id": os.getenv("FIREBASE_CLIENT_ID"),
            "auth_uri": os.getenv("FIREBASE_AUTH_URI"),
            "token_uri": os.getenv("FIREBASE_TOKEN_URI"),
            "auth_provider_x509_cert_url": os.getenv("FIREBASE_AUTH_PROVIDER_CERT_URL"),
            "client_x509_cert_url": os.getenv("FIREBASE_CLIENT_CERT_URL")
        }
        cred = credentials.Certificate(cred_dict)
    else:
        cred = credentials.Certificate("amlak-firebase-key.json")
    
    firebase_admin.initialize_app(cred, {
        'storageBucket': os.getenv("FIREBASE_STORAGE_BUCKET", "amlak-pro.appspot.com")
    })
    db = firestore.client()
    bucket = storage.bucket()
    logging.info("✅ Firebase initialized successfully")
    
except Exception as e:
    logging.error(f"❌ Firebase initialization failed: {e}")
    logging.error(
        "بررسی کنید که: ۱) فایل .env (دقیقاً با همین اسم، نه env.txt) کنار app.py باشد، "
        "۲) همه‌ی متغیرهای FIREBASE_* در آن پر شده باشند، "
        "۳) FIREBASE_PRIVATE_KEY بین دو علامت \" \" و با \\n داخلش باشد."
    )
    if os.getenv('VERCEL'):
        logging.warning("⚠️ Running on Vercel with limited functionality")
    else:
        exit(1)

def serialize_doc(doc):
    data = doc.to_dict()
    data['id'] = doc.id
    for key, value in data.items():
        if isinstance(value, datetime):
            data[key] = value.isoformat()
        elif isinstance(value, firestore.DocumentReference):
            data[key] = value.path
    return data

def validate_positive_int(value, field_name):
    try:
        val = int(value)
        if val < 0:
            raise ValueError(f"{field_name} نمی‌تواند منفی باشد")
        return val
    except (ValueError, TypeError):
        raise ValueError(f"{field_name} باید عدد معتبر باشد")

def get_current_balance():
    try:
        balance_doc = db.collection('system').document('balance').get()
        if balance_doc.exists:
            return balance_doc.to_dict().get('amount', 0)
    except:
        pass
    return 0

def update_balance(transaction_type, amount):
    try:
        balance_ref = db.collection('system').document('balance')
        balance_doc = balance_ref.get()
        
        current_balance = 0
        if balance_doc.exists:
            current_balance = balance_doc.to_dict().get('amount', 0)
        
        if transaction_type in ['income', 'commission']:
            new_balance = current_balance + amount
        else:
            new_balance = current_balance - amount
        
        balance_ref.set({'amount': new_balance, 'updated_at': firestore.SERVER_TIMESTAMP})
        return new_balance
    except:
        return 0

@app.route('/api/properties', methods=['GET', 'POST', 'OPTIONS'])
def handle_properties():
    if request.method == 'OPTIONS':
        return '', 200
    
    if request.method == 'POST':
        try:
            data = request.form.to_dict()
            files = request.files.getlist('images')
            
            required_fields = ['title', 'price', 'area', 'region']
            missing = [f for f in required_fields if not data.get(f)]
            if missing:
                return jsonify({
                    'success': False, 
                    'error': f"فیلدهای {', '.join(missing)} الزامی هستند"
                }), 400
            
            image_urls = []
            for file in files:
                if file and file.filename:
                    filename = f"properties/{uuid.uuid4()}_{file.filename}"
                    blob = bucket.blob(filename)
                    blob.upload_from_file(file, content_type=file.content_type)
                    blob.make_public()
                    image_urls.append(blob.public_url)
            
            property_data = {
                'title': data['title'],
                'price': validate_positive_int(data['price'], 'قیمت'),
                'area': validate_positive_int(data['area'], 'متراژ'),
                'region': data['region'],
                'address': data.get('address', ''),
                'plaque': data.get('plaque', ''),
                'floor': data.get('floor', ''),
                'status': data.get('status', 'available'),
                'floor_type': data.get('floor_type', ''),
                'has_package': data.get('has_package') == 'on',
                'has_warehouse': data.get('has_warehouse') == 'on',
                'has_parking': data.get('has_parking') == 'on',
                'has_elevator': data.get('has_elevator') == 'on',
                'description': data.get('description', ''),
                'location_link': data.get('location_link', ''),
                'images': image_urls,
                'owner_name': data.get('owner_name', ''),
                'owner_phone': data.get('owner_phone', ''),
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP
            }
            
            doc_ref = db.collection('properties').add(property_data)
            return jsonify({'success': True, 'id': doc_ref[1].id}), 201
            
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logging.error(f"Error adding property: {e}")
            return jsonify({'success': False, 'error': 'خطا در ثبت ملک'}), 500
    
    else:
        try:
            properties = []
            docs = db.collection('properties').stream()
            for doc in docs:
                properties.append(serialize_doc(doc))
            return jsonify(properties), 200
        except Exception as e:
            logging.error(f"Error fetching properties: {e}")
            return jsonify({'error': 'خطا در دریافت لیست ملک‌ها'}), 500

@app.route('/api/accounting/<action>', methods=['GET', 'POST', 'OPTIONS'])
def accounting(action):
    if request.method == 'OPTIONS':
        return '', 200
    
    if action == 'add-transaction':
        try:
            data = request.json
            
            if not data.get('amount'):
                return jsonify({'success': False, 'error': 'مبلغ الزامی است'}), 400
            
            transaction = {
                'type': data.get('type', 'income'),
                'category': data.get('category', 'other'),
                'amount': validate_positive_int(data['amount'], 'مبلغ'),
                'description': data.get('description', ''),
                'property_id': data.get('property_id', ''),
                'property_title': data.get('property_title', ''),
                'contract_id': data.get('contract_id', ''),
                'date': firestore.SERVER_TIMESTAMP,
                'created_by': data.get('user', 'سیستم'),
                'payment_method': data.get('payment_method', 'cash')
            }
            
            doc_ref = db.collection('transactions').add(transaction)
            update_balance(transaction['type'], transaction['amount'])
            
            return jsonify({'success': True, 'id': doc_ref[1].id}), 201
            
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logging.error(f"Error adding transaction: {e}")
            return jsonify({'success': False, 'error': 'خطا در ثبت تراکنش'}), 500
    
    elif action == 'report':
        try:
            transactions = []
            docs = db.collection('transactions').stream()
            
            total_income = 0
            total_expense = 0
            total_commission = 0
            
            for doc in docs:
                trans = serialize_doc(doc)
                transactions.append(trans)
                
                if trans.get('type') == 'income':
                    total_income += trans.get('amount', 0)
                elif trans.get('type') == 'expense':
                    total_expense += trans.get('amount', 0)
                elif trans.get('type') == 'commission':
                    total_commission += trans.get('amount', 0)
            
            return jsonify({
                'transactions': transactions,
                'summary': {
                    'total_income': total_income,
                    'total_expense': total_expense,
                    'total_commission': total_commission,
                    'net_profit': total_income + total_commission - total_expense,
                    'balance': get_current_balance()
                }
            }), 200
            
        except Exception as e:
            logging.error(f"Error getting report: {e}")
            return jsonify({'error': 'خطا در دریافت گزارش'}), 500
    
    elif action == 'balance':
        return jsonify({'balance': get_current_balance()}), 200

    else:
        return jsonify({'success': False, 'error': f"عملیات '{action}' پشتیبانی نمی‌شود"}), 404

@app.route('/api/contracts', methods=['GET', 'POST', 'OPTIONS'])
def handle_contracts():
    if request.method == 'OPTIONS':
        return '', 200
    
    if request.method == 'POST':
        try:
            data = request.json
            
            required = ['property_id', 'amount', 'contract_type']
            missing = [f for f in required if not data.get(f)]
            if missing:
                return jsonify({'success': False, 'error': f"فیلدهای {', '.join(missing)} الزامی هستند"}), 400
            
            contract_data = {
                'contract_number': data.get('contract_number', f"CON-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4]}"),
                'property_id': data['property_id'],
                'property_title': data.get('property_title', ''),
                'customer_id': data.get('customer_id', ''),
                'customer_name': data.get('customer_name', ''),
                'customer_phone': data.get('customer_phone', ''),
                'customer_national_id': data.get('customer_national_id', ''),
                'owner_id': data.get('owner_id', ''),
                'owner_name': data.get('owner_name', ''),
                'contract_type': data['contract_type'],
                'amount': validate_positive_int(data['amount'], 'مبلغ'),
                'commission': validate_positive_int(data.get('commission', 0), 'کمیسیون'),
                'commission_percent': data.get('commission_percent', '2.5'),
                'start_date': data.get('start_date', datetime.now().isoformat()),
                'end_date': data.get('end_date', ''),
                'status': 'active',
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP
            }
            
            doc_ref = db.collection('contracts').add(contract_data)
            
            if contract_data['commission'] > 0:
                commission_transaction = {
                    'type': 'commission',
                    'category': 'contract_commission',
                    'amount': contract_data['commission'],
                    'description': f"کمیسیون قرارداد {contract_data['contract_number']} - {contract_data['property_title']}",
                    'property_id': contract_data['property_id'],
                    'contract_id': doc_ref[1].id,
                    'date': firestore.SERVER_TIMESTAMP,
                    'payment_method': 'cash'
                }
                db.collection('transactions').add(commission_transaction)
                update_balance('commission', contract_data['commission'])
            
            return jsonify({'success': True, 'id': doc_ref[1].id}), 201
            
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logging.error(f"Error adding contract: {e}")
            return jsonify({'success': False, 'error': 'خطا در ثبت قرارداد'}), 500
    
    else:
        try:
            contracts = []
            docs = db.collection('contracts').order_by('created_at', direction=firestore.Query.DESCENDING).stream()
            for doc in docs:
                contracts.append(serialize_doc(doc))
            return jsonify(contracts), 200
        except Exception as e:
            logging.error(f"Error fetching contracts: {e}")
            return jsonify({'error': 'خطا در دریافت قراردادها'}), 500

@app.route('/api/dashboard', methods=['GET', 'OPTIONS'])
def get_dashboard():
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        properties = db.collection('properties').stream()
        total_properties = 0
        sold_properties = 0
        available_properties = 0
        
        for prop in properties:
            total_properties += 1
            prop_data = prop.to_dict()
            status = prop_data.get('status')
            if status == 'sold':
                sold_properties += 1
            elif status == 'available':
                available_properties += 1
        
        balance = get_current_balance()
        
        contracts = db.collection('contracts').stream()
        active_contracts = 0
        total_commission = 0
        
        for contract in contracts:
            contract_data = contract.to_dict()
            if contract_data.get('status') == 'active':
                active_contracts += 1
                total_commission += contract_data.get('commission', 0)
        
        recent_transactions = []
        try:
            trans_docs = db.collection('transactions').order_by('date', direction=firestore.Query.DESCENDING).limit(5).stream()
            for trans in trans_docs:
                recent_transactions.append(serialize_doc(trans))
        except:
            pass
        
        return jsonify({
            'properties': {
                'total': total_properties,
                'sold': sold_properties,
                'available': available_properties
            },
            'financial': {
                'current_balance': balance,
                'total_commission': total_commission,
                'active_contracts': active_contracts
            },
            'recent_transactions': recent_transactions
        }), 200
        
    except Exception as e:
        logging.error(f"Error getting dashboard: {e}")
        return jsonify({'error': 'خطا در دریافت اطلاعات داشبورد'}), 500

@app.route('/api/customers', methods=['GET', 'POST', 'OPTIONS'])
def handle_customers():
    if request.method == 'OPTIONS':
        return '', 200
    
    if request.method == 'POST':
        try:
            data = request.json
            
            required = ['name', 'phone']
            missing = [f for f in required if not data.get(f)]
            if missing:
                return jsonify({'success': False, 'error': f"فیلدهای {', '.join(missing)} الزامی هستند"}), 400
            
            customer_data = {
                'name': data['name'],
                'phone': data['phone'],
                'national_id': data.get('national_id', ''),
                'address': data.get('address', ''),
                'email': data.get('email', ''),
                'type': data.get('type', 'buyer'),
                'notes': data.get('notes', ''),
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP
            }
            
            doc_ref = db.collection('customers').add(customer_data)
            return jsonify({'success': True, 'id': doc_ref[1].id}), 201
            
        except Exception as e:
            logging.error(f"Error adding customer: {e}")
            return jsonify({'success': False, 'error': 'خطا در ثبت مشتری'}), 500
    
    else:
        try:
            customers = []
            docs = db.collection('customers').order_by('created_at', direction=firestore.Query.DESCENDING).stream()
            for doc in docs:
                customers.append(serialize_doc(doc))
            return jsonify(customers), 200
        except Exception as e:
            logging.error(f"Error fetching customers: {e}")
            return jsonify({'error': 'خطا در دریافت مشتریان'}), 500

@app.route('/api/owners', methods=['GET', 'POST', 'OPTIONS'])
def handle_owners():
    if request.method == 'OPTIONS':
        return '', 200
    
    if request.method == 'POST':
        try:
            data = request.json
            
            required = ['name', 'phone']
            missing = [f for f in required if not data.get(f)]
            if missing:
                return jsonify({'success': False, 'error': f"فیلدهای {', '.join(missing)} الزامی هستند"}), 400
            
            owner_data = {
                'name': data['name'],
                'phone': data['phone'],
                'national_id': data.get('national_id', ''),
                'address': data.get('address', ''),
                'email': data.get('email', ''),
                'notes': data.get('notes', ''),
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP
            }
            
            doc_ref = db.collection('owners').add(owner_data)
            return jsonify({'success': True, 'id': doc_ref[1].id}), 201
            
        except Exception as e:
            logging.error(f"Error adding owner: {e}")
            return jsonify({'success': False, 'error': 'خطا در ثبت مالک'}), 500
    
    else:
        try:
            owners = []
            docs = db.collection('owners').order_by('created_at', direction=firestore.Query.DESCENDING).stream()
            for doc in docs:
                owners.append(serialize_doc(doc))
            return jsonify(owners), 200
        except Exception as e:
            logging.error(f"Error fetching owners: {e}")
            return jsonify({'error': 'خطا در دریافت مالکان'}), 500

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)