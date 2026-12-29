from flask import Flask, render_template, request, redirect, url_for, send_file, session
import sqlite3
import pandas as pd
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'supermarket_mini_secret_key'

def init_db():
    conn = sqlite3.connect('toko_kelontong.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama_barang TEXT NOT NULL,
            kategori TEXT DEFAULT 'Umum',
            stok INTEGER NOT NULL,
            harga_jual REAL NOT NULL
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tanggal TEXT NOT NULL,
            product_id INTEGER,
            qty INTEGER NOT NULL,
            total_harga REAL NOT NULL,
            kembalian REAL DEFAULT 0,
            FOREIGN KEY (product_id) REFERENCES products (id)
        )
    ''')
    conn.commit()
    conn.close()

@app.before_request
def require_login():
    allowed_routes = ['login', 'static']
    if 'logged_in' not in session and request.endpoint not in allowed_routes:
        return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()
        
        if username == 'admin' and password == '12345':
            session['logged_in'] = True
            session['username'] = 'admin'
            session['role'] = 'admin'
            return redirect(url_for('index'))
        elif username == 'kasir' and password == '12345':
            session['logged_in'] = True
            session['username'] = 'kasir'
            session['role'] = 'kasir'
            return redirect(url_for('index'))
        else:
            error = 'Username atau Password salah! (Gunakan admin/12345 atau kasir/12345)'
            
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
def index():
    search_query = request.args.get('search', '').strip()
    selected_category = request.args.get('category', '').strip()
    
    conn = sqlite3.connect('toko_kelontong.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT DISTINCT kategori FROM products")
    categories = [row['kategori'] for row in cursor.fetchall()]
    
    query = "SELECT * FROM products WHERE 1=1"
    params = []
    
    if search_query:
        query += " AND nama_barang LIKE ?"
        params.append('%' + search_query + '%')
        
    if selected_category and selected_category != 'Semua':
        query += " AND kategori = ?"
        params.append(selected_category)
        
    cursor.execute(query, params)
    products = cursor.fetchall()
    
    cursor.execute("""
        SELECT t.id, t.tanggal, p.nama_barang, t.qty, t.total_harga, t.kembalian
        FROM transactions t
        JOIN products p ON t.product_id = p.id
        ORDER BY t.id DESC
    """)
    transactions = cursor.fetchall()
    
    cursor.execute("SELECT SUM(total_harga) FROM transactions")
    total_pendapatan = cursor.fetchone()[0] or 0
    
    cursor.execute("""
        SELECT SUBSTR(tanggal, 1, 10) as tgl, SUM(total_harga) as harian
        FROM transactions
        GROUP BY tgl
        ORDER BY tgl ASC
        LIMIT 7
    """)
    chart_data = cursor.fetchall()
    chart_labels = [row['tgl'] for row in chart_data]
    chart_values = [row['harian'] for row in chart_data]

    cursor.execute("SELECT * FROM products")
    all_products = cursor.fetchall()
    low_stock = [p for p in all_products if p['stok'] <= 5]
    
    conn.close()
    
    cart = session.get('cart', [])
    cart_total = sum(item['subtotal'] for item in cart)
    role = session.get('role', 'admin')
    
    # Pemisahan Halaman Berdasarkan Role
    if role == 'kasir':
        return render_template('kasir.html',
                               products=products,
                               all_products=all_products,
                               transactions=transactions,
                               total_pendapatan=total_pendapatan,
                               low_stock=low_stock,
                               search_query=search_query,
                               categories=categories,
                               selected_category=selected_category,
                               cart=cart,
                               cart_total=cart_total)
    else:
        return render_template('index.html', 
                               products=products, 
                               all_products=all_products,
                               transactions=transactions, 
                               total_pendapatan=total_pendapatan, 
                               low_stock=low_stock, 
                               search_query=search_query,
                               categories=categories,
                               selected_category=selected_category,
                               cart=cart,
                               cart_total=cart_total,
                               chart_labels=chart_labels,
                               chart_values=chart_values)

@app.route('/add_to_cart', methods=['POST'])
def add_to_cart():
    product_id = int(request.form.get('product_id'))
    qty = int(request.form.get('qty', 1))
    
    conn = sqlite3.connect('toko_kelontong.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, nama_barang, stok, harga_jual FROM products WHERE id = ?", (product_id,))
    prod = cursor.fetchone()
    conn.close()
    
    if prod:
        p_id, nama_barang, stok, harga_jual = prod
        if stok >= qty:
            if 'cart' not in session:
                session['cart'] = []
            
            cart = session['cart']
            found = False
            for item in cart:
                if item['product_id'] == p_id:
                    if stok >= (item['qty'] + qty):
                        item['qty'] += qty
                        item['subtotal'] = item['qty'] * harga_jual
                    found = True
                    break
            
            if not found:
                cart.append({
                    'product_id': p_id,
                    'nama_barang': nama_barang,
                    'qty': qty,
                    'harga_jual': harga_jual,
                    'subtotal': qty * harga_jual
                })
            session['cart'] = cart
            
    return redirect(url_for('index'))

@app.route('/remove_from_cart/<int:index>')
def remove_from_cart(index):
    cart = session.get('cart', [])
    if 0 <= index < len(cart):
        cart.pop(index)
        session['cart'] = cart
    return redirect(url_for('index'))

@app.route('/checkout_cart', methods=['POST'])
def checkout_cart():
    payment_method = request.form.get('payment_method', 'Tunai')
    cart = session.get('cart', [])
    
    if not cart:
        return redirect(url_for('index'))
        
    cart_total = sum(item['subtotal'] for item in cart)
    
    if payment_method == 'Tunai':
        cash_input = request.form.get('cash_paid', '0')
        cash_paid = float(cash_input) if cash_input.strip() != '' else 0.0
        if cash_paid < cart_total:
            return redirect(url_for('index'))
    else:
        cash_paid = cart_total
        
    conn = sqlite3.connect('toko_kelontong.db')
    cursor = conn.cursor()
    
    tanggal = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    total_items = len(cart)
    
    for i, item in enumerate(cart):
        p_id = item['product_id']
        qty = item['qty']
        subtotal = item['subtotal']
        
        item_kembalian = (cash_paid - cart_total) if (i == total_items - 1 and payment_method == 'Tunai') else 0
        
        cursor.execute("UPDATE products SET stok = stok - ? WHERE id = ?", (qty, p_id))
        cursor.execute("INSERT INTO transactions (tanggal, product_id, qty, total_harga, kembalian) VALUES (?, ?, ?, ?, ?)",
                       (tanggal, p_id, qty, subtotal, item_kembalian))
                       
    conn.commit()
    conn.close()
    
    session['last_receipt'] = {
        'tanggal': tanggal,
        'cart_items': cart,
        'total': cart_total,
        'payment_method': payment_method,
        'cash_paid': cash_paid,
        'change': (cash_paid - cart_total) if payment_method == 'Tunai' else 0
    }
    
    session['cart'] = []
    return redirect(url_for('print_receipt'))

@app.route('/receipt')
def print_receipt():
    receipt_data = session.get('last_receipt')
    if not receipt_data:
        return redirect(url_for('index'))
    return render_template('struk.html', receipt=receipt_data)

@app.route('/add_product', methods=['POST'])
def add_product():
    if session.get('role') != 'admin':
        return redirect(url_for('index'))
        
    nama_barang = request.form.get('nama_barang', '').strip().lower()
    kategori = request.form.get('kategori', 'Umum').strip()
    stok_tambah = int(request.form.get('stok', 0))
    harga_jual = float(request.form.get('harga_jual', 0))
    
    conn = sqlite3.connect('toko_kelontong.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, stok FROM products WHERE LOWER(nama_barang) = ?", (nama_barang,))
    existing = cursor.fetchone()
    
    if existing:
        prod_id, current_stok = existing
        new_stok = current_stok + stok_tambah
        cursor.execute("UPDATE products SET stok = ?, harga_jual = ?, kategori = ? WHERE id = ?", (new_stok, harga_jual, kategori, prod_id))
    else:
        cursor.execute("INSERT INTO products (nama_barang, kategori, stok, harga_jual) VALUES (?, ?, ?, ?)", (nama_barang, kategori, stok_tambah, harga_jual))
        
    conn.commit()
    conn.close()
    return redirect(url_for('index'))

@app.route('/restock/<int:id>', methods=['POST'])
def restock(id):
    if session.get('role') != 'admin':
        return redirect(url_for('index'))
        
    tambah_stok = int(request.form.get('tambah_stok', 0))
    conn = sqlite3.connect('toko_kelontong.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE products SET stok = stok + ? WHERE id = ?", (tambah_stok, id))
    conn.commit()
    conn.close()
    return redirect(url_for('index'))

@app.route('/delete_transaction/<int:id>', methods=['POST'])
def delete_transaction(id):
    if session.get('role') != 'admin':
        return redirect(url_for('index'))
        
    conn = sqlite3.connect('toko_kelontong.db')
    cursor = conn.cursor()
    cursor.execute("SELECT product_id, qty FROM transactions WHERE id = ?", (id,))
    trx = cursor.fetchone()
    
    if trx:
        product_id, qty = trx
        cursor.execute("UPDATE products SET stok = stok + ? WHERE id = ?", (qty, product_id))
        cursor.execute("DELETE FROM transactions WHERE id = ?", (id,))
        
    conn.commit()
    conn.close()
    return redirect(url_for('index'))

@app.route('/export_report')
def export_report():
    if session.get('role') != 'admin':
        return redirect(url_for('index'))
        
    conn = sqlite3.connect('toko_kelontong.db')
    query = """
        SELECT t.id AS 'ID Transaksi', t.tanggal AS 'Tanggal & Waktu', 
               p.nama_barang AS 'Nama Barang', t.qty AS 'Jumlah Beli', 
               t.total_harga AS 'Total Harga (Rp)', t.kembalian AS 'Kembalian (Rp)'
        FROM transactions t
        JOIN products p ON t.product_id = p.id
    """
    df = pd.read_sql(query, conn)
    conn.close()
    
    file_path = 'Laporan_Keuangan_Supermarket_Mini.xlsx'
    df.to_excel(file_path, index=False)
    return send_file(file_path, as_attachment=True)

import os

init_db()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port, debug=False) 