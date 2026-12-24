from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from flask import send_file
import io
import smtplib
from email.message import EmailMessage
import os
from apscheduler.schedulers.background import BackgroundScheduler
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, datetime, timedelta
from flask import Flask, render_template, request, redirect, flash, session
import sqlite3
from dotenv import load_dotenv

app = Flask(__name__)
load_dotenv()

EMAIL_ADDRESS = os.getenv('EMAIL_ADDRESS')
EMAIL_PASSWORD = os.getenv('EMAIL_PASSWORD')

app.secret_key = "expense_tracker_secret"
app.permanent_session_lifetime = timedelta(hours=2)

# Database Connection
def get_db_connection():

    connection = sqlite3.connect(
        'expenses.db',
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute('PRAGMA busy_timeout = 30000')

    return connection

# Create Daily Website Notification
def create_daily_notification(user_id):

    connection = get_db_connection()
    print("Reminder database:", connection.execute("PRAGMA database_list").fetchall()[0]["file"], flush=True)

    try:
        today = date.today().strftime('%Y-%m-%d')

        # Check whether user added an expense today
        expense = connection.execute(
            '''SELECT id FROM expenses
               WHERE user_id = ?
               AND expense_date = ?
               LIMIT 1''',
            (user_id, today)
        ).fetchone()

        if expense:
            return

        message = "You have not added any expenses today. Remember to update your expenses."

        # Prevent duplicate notifications
        existing = connection.execute(
            '''SELECT id FROM notifications
               WHERE user_id = ?
               AND message = ?
               AND date(created_at) = ?
               LIMIT 1''',
            (user_id, message, today)
        ).fetchone()

        if not existing:

            connection.execute(
                '''INSERT INTO notifications
                   (user_id, message, created_at, is_read)
                   VALUES (?, ?, ?, 0)''',
                (
                    user_id,
                    message,
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                )
            )

            connection.commit()

    except sqlite3.Error as error:
        connection.rollback()
        print("Notification database error:", error)

    finally:
        connection.close()
    # Send Expense Reminder Email
def send_email_reminder(recipient_email, username):

    if not EMAIL_ADDRESS or not EMAIL_PASSWORD:
        print("Email configuration is missing.")
        return False

    message = EmailMessage()

    message['Subject'] = "Daily Expense Reminder"
    message['From'] = EMAIL_ADDRESS
    message['To'] = recipient_email

    message.set_content(
        f"""Hello {username},

You have not added any expenses today.

Please update your Personal Expense Tracker.

Regards,
Personal Expense Tracker
"""
    )

    try:
        with smtplib.SMTP_SSL(
            'smtp.gmail.com', 465
        ) as server:

            server.login(
                EMAIL_ADDRESS,
                EMAIL_PASSWORD
            )

            server.send_message(message)

        print("Reminder email sent successfully.")
        return True

    except Exception as error:
        print("Email sending failed:", error)
        return False
# Check Daily Expenses and Send Reminders
def check_all_users_daily_expenses():
    print("Daily reminder job started", flush=True)
    print("Daily reminder checking started:", datetime.now())

    # Get all registered users
    connection = get_db_connection()

    try:
        users = connection.execute(
            'SELECT id, username, email FROM users'
        ).fetchall()

    finally:
        connection.close()

    today = date.today().strftime('%Y-%m-%d')
    print("Users found:", len(users), flush=True)
    for user in users:

        user_id = user['id']

        print("Checking user:", user['username'])

        # Check today's expense and reminder log
        connection = get_db_connection()

        try:
            expense = connection.execute(
                '''SELECT id FROM expenses
                   WHERE user_id = ?
                   AND expense_date = ?
                   LIMIT 1''',
                (user_id, today)
            ).fetchone()

            reminder = connection.execute(
                '''SELECT id FROM reminder_logs
                   WHERE user_id = ?
                   AND reminder_date = ?''',
                (user_id, today)
            ).fetchone()

        finally:
            connection.close()

        print("Reminder date:", today, flush=True)
        print("Expense found:", bool(expense),
      "Reminder log found:", bool(reminder), flush=True)
        if not expense:

            # Create website notification
            create_daily_notification(user_id)

            # Send email only if no reminder log exists
            if not reminder:

                email_sent = False

                if user['email']:
                    email_sent = send_email_reminder(
                        user['email'],
                        user['username']
                    )
                    print("Email sent:", email_sent, flush=True)
                # Save email reminder log
                connection = get_db_connection()

                try:
                    connection.execute(
                        '''INSERT INTO reminder_logs
                           (user_id, reminder_date, email_sent)
                           VALUES (?, ?, ?)''',
                        (user_id, today, int(email_sent))
                    )

                    connection.commit()

                finally:
                    connection.close()

        print("Reminder checked for:", user['username'])

    print("Daily reminder checking completed.")
# Database Setup
def setup_user_database():

    connection = get_db_connection()
    # Users Table
    connection.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT,
                password_hash TEXT NOT NULL
            )
        ''')
    # Expenses Table
    connection.execute('''
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            expense_name TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
           expense_date TEXT NOT NULL,
user_id INTEGER
        )
    ''')
    # Add user_id to existing expenses table if missing
    columns = connection.execute(
        "PRAGMA table_info(expenses)"
    ).fetchall()

    column_names = [column['name'] for column in columns]

    if 'user_id' not in column_names:
        connection.execute(
            "ALTER TABLE expenses ADD COLUMN user_id INTEGER"
        )

    # Monthly Budgets Table
    connection.execute('''
        CREATE TABLE IF NOT EXISTS budgets (
            month TEXT PRIMARY KEY,
            amount REAL NOT NULL
        )
    ''')
    

    connection.execute('''
        CREATE TABLE IF NOT EXISTS user_budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            month TEXT NOT NULL,
            amount REAL NOT NULL,
            UNIQUE(user_id, month)
        )
    ''')
    # Reminder Logs Table
    connection.execute('''
        CREATE TABLE IF NOT EXISTS reminder_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            reminder_date TEXT NOT NULL,
            email_sent INTEGER DEFAULT 0,
            UNIQUE(user_id, reminder_date)
        )
    ''')
# Website Notifications Table
    connection.execute('''
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            is_read INTEGER DEFAULT 0
        )
    ''')
    first_user = connection.execute(
        'SELECT id FROM users ORDER BY id ASC LIMIT 1'
    ).fetchone()

    if first_user:

        first_user_id = first_user['id']

        connection.execute(
            '''UPDATE expenses
               SET user_id = ?
               WHERE user_id IS NULL''',
            (first_user_id,)
        )

        old_budgets = connection.execute(
            'SELECT month, amount FROM budgets'
        ).fetchall()

        for budget in old_budgets:

            connection.execute(
                '''INSERT OR IGNORE INTO user_budgets
                   (user_id, month, amount)
                   VALUES (?, ?, ?)''',
                (
                    first_user_id,
                    budget['month'],
                    budget['amount']
                )
            )

    connection.commit()
    connection.close()

# Login Protection
def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if 'user_id' not in session:
            flash("Please login to access this page.")
            return redirect('/login')

        return function(*args, **kwargs)

    return wrapper
# Notifications Page
@app.route('/notifications')
@login_required
def notifications_page():

    connection = get_db_connection()

    notifications = connection.execute(
        '''SELECT * FROM notifications
           WHERE user_id = ?
           ORDER BY id DESC''',
        (session['user_id'],)
    ).fetchall()
    
    connection.close()

    return render_template(
        'notifications.html',
        notifications=notifications
    )
# User Logout
@app.route('/logout', methods=['POST'])
@login_required
def logout():

    session.clear()

    flash("You have logged out successfully.")

    return redirect('/login')


# User Registration
@app.route('/register', methods=['GET', 'POST'])
def register():

    if request.method == 'POST':

        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not username or not email or not password or not confirm_password:
            flash("Please fill in all fields.")
            return redirect('/register')

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect('/register')

        if password != confirm_password:
            flash("Passwords do not match.")
            return redirect('/register')

        connection = get_db_connection()

        existing_user = connection.execute(
            'SELECT id FROM users WHERE username = ?',
            (username,)
        ).fetchone()

        if existing_user:
            connection.close()
            flash("Username already exists. Choose another username.")
            return redirect('/register')

        existing_email = connection.execute(
            '''SELECT id FROM users
               WHERE email = ?''',
            (email,)
        ).fetchone()

        if existing_email:
            connection.close()
            flash("Email address already registered.")
            return redirect('/register')

        password_hash = generate_password_hash(password)

        connection.execute(
            '''INSERT INTO users
               (username, email, password_hash)
               VALUES (?, ?, ?)''',
            (username, email, password_hash)
        )

        connection.commit()
        connection.close()

        flash("Registration successful. Please login.")
        return redirect('/login')

    return render_template('register.html')


# User Login
@app.route('/login', methods=['GET', 'POST'])
def login():

    if 'user_id' in session:

        connection = get_db_connection()

        user = connection.execute(
            'SELECT email FROM users WHERE id = ?',
            (session['user_id'],)
        ).fetchone()

        connection.close()

        if user and not user['email']:
            return redirect('/update-email')

        return redirect('/')

    if request.method == 'POST':

        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        connection = get_db_connection()

        user = connection.execute(
            'SELECT * FROM users WHERE username = ?',
            (username,)
        ).fetchone()

        connection.close()

        if user and check_password_hash(
            user['password_hash'], password
        ):

            session.clear()
            session['user_id'] = user['id']
            session['username'] = user['username']
            session.permanent = True

            flash("Login successful!")

            if not user['email']:
                return redirect('/update-email')

            return redirect('/')

        flash("Invalid username or password.")
        return redirect('/login')

    return render_template('login.html')


# Update Email Address
@app.route('/update-email', methods=['GET', 'POST'])
@login_required
def update_email():

    connection = get_db_connection()

    user_id = session['user_id']

    user = connection.execute(
        'SELECT email FROM users WHERE id = ?',
        (user_id,)
    ).fetchone()

    if user is None:
        connection.close()
        session.clear()
        return redirect('/login')

    if request.method == 'POST':

        email = request.form.get('email', '').strip().lower()

        if not email:
            connection.close()
            flash("Please enter your email address.")
            return redirect('/update-email')

        if '@' not in email or '.' not in email.split('@')[-1]:
            connection.close()
            flash("Please enter a valid email address.")
            return redirect('/update-email')

        existing_email = connection.execute(
            '''SELECT id FROM users
               WHERE email = ? AND id != ?''',
            (email, user_id)
        ).fetchone()

        if existing_email:
            connection.close()
            flash("This email address is already registered.")
            return redirect('/update-email')

        connection.execute(
            'UPDATE users SET email = ? WHERE id = ?',
            (email, user_id)
        )

        connection.commit()
        connection.close()

        flash("Email address updated successfully!")
        return redirect('/')

    connection.close()

    return render_template('update_email.html')
# Account Settings - Change Email
@app.route('/account-settings', methods=['GET', 'POST'])
@login_required
def account_settings():

    connection = get_db_connection()

    user_id = session['user_id']

    user = connection.execute(
        'SELECT email FROM users WHERE id = ?',
        (user_id,)
    ).fetchone()

    if user is None:
        connection.close()
        session.clear()
        return redirect('/login')

    current_email = user['email'] or "No email registered"

    if request.method == 'POST':

        new_email = request.form.get(
            'email', ''
        ).strip().lower()

        if not new_email:
            connection.close()
            flash("Please enter an email address.")
            return redirect('/account-settings')

        if '@' not in new_email or '.' not in new_email.split('@')[-1]:
            connection.close()
            flash("Please enter a valid email address.")
            return redirect('/account-settings')

        existing_email = connection.execute(
            '''SELECT id FROM users
               WHERE email = ? AND id != ?''',
            (new_email, user_id)
        ).fetchone()

        if existing_email:
            connection.close()
            flash("This email address is already registered.")
            return redirect('/account-settings')

        if new_email == current_email:
            connection.close()
            flash("This is already your registered email address.")
            return redirect('/account-settings')

        connection.execute(
            'UPDATE users SET email = ? WHERE id = ?',
            (new_email, user_id)
        )

        connection.commit()
        connection.close()

        flash("Email address changed successfully!")
        return redirect('/account-settings')

    connection.close()

    return render_template(
        'account_settings.html',
        current_email=current_email
    )
#mark_notification_read()
@app.route('/mark-notification-read/<int:notification_id>', methods=['POST'])
@login_required
def mark_notification_read(notification_id):

    connection = get_db_connection()

    connection.execute(
        '''UPDATE notifications
           SET is_read = 1
           WHERE id = ? AND user_id = ?''',
        (notification_id, session['user_id'])
    )

    connection.commit()
    connection.close()

    flash("Notification marked as read.")

    return redirect('/notifications')
# Dashboard
@app.route('/')
@login_required
def home():

    connection = get_db_connection()

    user_id = session['user_id']

    today = date.today()
    today_string = today.strftime('%Y-%m-%d')
    month = today.strftime('%Y-%m')

    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)

    week_start_string = week_start.strftime('%Y-%m-%d')
    week_end_string = week_end.strftime('%Y-%m-%d')

    total = connection.execute(
        '''SELECT COALESCE(SUM(amount), 0)
           FROM expenses
           WHERE user_id = ?''',
        (user_id,)
    ).fetchone()[0]

    monthly_spent = connection.execute(
        '''SELECT COALESCE(SUM(amount), 0)
           FROM expenses
           WHERE user_id = ?
           AND expense_date >= ?
           AND expense_date < date(?, '+1 month')''',
        (user_id, month + '-01', month + '-01')
    ).fetchone()[0]

    daily_expenses = connection.execute(
        '''SELECT * FROM expenses
           WHERE user_id = ?
           AND expense_date = ?
           ORDER BY id DESC''',
        (user_id, today_string)
    ).fetchall()

    daily_total = sum(
        expense['amount'] for expense in daily_expenses
    )

    weekly_expenses = connection.execute(
        '''SELECT * FROM expenses
           WHERE user_id = ?
           AND expense_date BETWEEN ? AND ?
           ORDER BY expense_date DESC, id DESC''',
        (user_id, week_start_string, week_end_string)
    ).fetchall()

    weekly_total = sum(
        expense['amount'] for expense in weekly_expenses
    )

    monthly_expenses = connection.execute(
        '''SELECT * FROM expenses
           WHERE user_id = ?
           AND expense_date >= ?
           AND expense_date < date(?, '+1 month')
           ORDER BY expense_date DESC, id DESC''',
        (user_id, month + '-01', month + '-01')
    ).fetchall()

    budget_data = connection.execute(
        '''SELECT amount FROM user_budgets
           WHERE user_id = ? AND month = ?''',
        (user_id, month)
    ).fetchone()

    budget_amount = budget_data['amount'] if budget_data else 0
    remaining = budget_amount - monthly_spent

    expenses = connection.execute(
        '''SELECT * FROM expenses
           WHERE user_id = ?
           ORDER BY id DESC LIMIT 5''',
        (user_id,)
    ).fetchall()

    category_totals = connection.execute(
        '''SELECT category, SUM(amount) AS total
           FROM expenses
           WHERE user_id = ?
           AND strftime('%Y-%m', expense_date) = ?
           GROUP BY category
           ORDER BY total DESC''',
        (user_id, month)
    ).fetchall()

    monthly_totals = connection.execute(
        '''SELECT strftime('%Y-%m', expense_date) AS month,
                  SUM(amount) AS total
           FROM expenses
           WHERE user_id = ?
           AND expense_date >= date('now', 'start of month', '-5 months')
           GROUP BY month
           ORDER BY month ASC''',
        (user_id,)
    ).fetchall()

    monthly_max = max(
        (item['total'] for item in monthly_totals),
        default=1
    )
# Get unread notifications for the logged-in user
    notifications = connection.execute(
        '''SELECT * FROM notifications
           WHERE user_id = ?
           AND is_read = 0
           ORDER BY id DESC''',
        (user_id,)
    ).fetchall()
    connection.close()

    return render_template(
        'index.html',
        total_expenses=total,
        monthly_spent=monthly_spent,
        budget_amount=budget_amount,
        remaining=remaining,
        recent_expenses=expenses,
        category_totals=category_totals,
        monthly_totals=monthly_totals,
        monthly_max=monthly_max,
        daily_expenses=daily_expenses,
        daily_total=daily_total,
        weekly_expenses=weekly_expenses,
        weekly_total=weekly_total,
        monthly_expenses=monthly_expenses,
        monthly_list_total=monthly_spent,
        week_start=week_start_string,
        week_end=week_end_string,
        notifications=notifications
    )


# Add Expense
@app.route('/add', methods=['GET', 'POST'])
@login_required
def add_expense():

    if request.method == 'POST':

        expense_name = request.form['expense_name']
        amount = request.form['amount']
        category = request.form['category']
        expense_date = request.form['expense_date']

        connection = get_db_connection()

        connection.execute(
            '''INSERT INTO expenses
            (expense_name, amount, category, expense_date, user_id)
            VALUES (?, ?, ?, ?, ?)''',
            (
                expense_name,
                amount,
                category,
                expense_date,
                session['user_id']
            )
        )

        connection.commit()
        connection.close()

        flash("Expense saved successfully!")
        return redirect('/')

    return render_template('add_expense.html')


# View Expenses
@app.route('/expenses')
@login_required
def view_expenses():

    connection = get_db_connection()

    expenses = connection.execute(
        '''SELECT * FROM expenses
           WHERE user_id = ?
           ORDER BY expense_date DESC''',
        (session['user_id'],)
    ).fetchall()

    connection.close()

    return render_template(
        'expenses.html',
        expenses=expenses
    )# Expense Reports
@app.route('/reports')
@login_required
def reports():

    connection = get_db_connection()
    user_id = session['user_id']

    total = connection.execute(
        '''SELECT COALESCE(SUM(amount), 0)
           FROM expenses
           WHERE user_id = ?''',
        (user_id,)
    ).fetchone()[0]

    category_totals = connection.execute(
        '''SELECT category, SUM(amount) AS total
           FROM expenses
           WHERE user_id = ?
           GROUP BY category''',
        (user_id,)
    ).fetchall()

    monthly_totals = connection.execute(
        '''SELECT strftime('%Y-%m', expense_date) AS month,
                  SUM(amount) AS total
           FROM expenses
           WHERE user_id = ?
           GROUP BY strftime('%Y-%m', expense_date)
           ORDER BY month ASC''',
        (user_id,)
    ).fetchall()

    connection.close()

    return render_template(
        'reports.html',
        total=total,
        category_totals=category_totals,
        monthly_totals=monthly_totals
    )

# Edit Expense
@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_expense(id):

    connection = get_db_connection()
    user_id = session['user_id']

    expense = connection.execute(
        '''SELECT * FROM expenses
           WHERE id = ? AND user_id = ?''',
        (id, user_id)
    ).fetchone()

    if expense is None:
        connection.close()
        flash("Expense not found.")
        return redirect('/expenses')

    if request.method == 'POST':

        expense_name = request.form['expense_name']
        amount = request.form['amount']
        category = request.form['category']
        expense_date = request.form['expense_date']

        connection.execute(
            '''UPDATE expenses
               SET expense_name = ?, amount = ?,
                   category = ?, expense_date = ?
               WHERE id = ? AND user_id = ?''',
            (
                expense_name,
                amount,
                category,
                expense_date,
                id,
                user_id
            )
        )

        connection.commit()
        connection.close()

        flash("Expense updated successfully!")
        return redirect('/expenses')

    connection.close()

    return render_template(
        'edit_expense.html',
        expense=expense
    )


# Delete Expense
@app.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete_expense(id):

    connection = get_db_connection()

    connection.execute(
        '''DELETE FROM expenses
           WHERE id = ? AND user_id = ?''',
        (id, session['user_id'])
    )

    connection.commit()
    connection.close()

    flash("Expense deleted successfully!")
    return redirect('/expenses')



# Monthly Budget
@app.route('/budget', methods=['GET', 'POST'])
@login_required
def budget():

    user_id = session['user_id']

    selected_month = request.args.get(
        'month',
        date.today().strftime('%Y-%m')
    )

    if request.method == 'POST':

        month = request.form.get('month')

        try:
            datetime.strptime(month, '%Y-%m')
            amount = float(request.form.get('amount'))

            if amount <= 0:
                raise ValueError

        except (ValueError, TypeError):

            flash("Please enter a valid month and budget amount.")
            return redirect('/budget')

        connection = get_db_connection()

        try:
            connection.execute(
                '''INSERT INTO user_budgets
                   (user_id, month, amount)
                   VALUES (?, ?, ?)
                   ON CONFLICT(user_id, month)
                   DO UPDATE SET amount = excluded.amount''',
                (user_id, month, amount)
            )

            connection.commit()

        except sqlite3.Error as error:
            connection.rollback()
            print("Budget database error:", error)
            flash("Unable to save budget. Please try again.")

            return redirect('/budget')

        finally:
            connection.close()

        flash("Monthly budget saved successfully.")

        return redirect('/budget?month=' + month)

    try:
        datetime.strptime(selected_month, '%Y-%m')
    except ValueError:
        selected_month = date.today().strftime('%Y-%m')

    connection = get_db_connection()

    try:
        budget_data = connection.execute(
            '''SELECT amount FROM user_budgets
               WHERE user_id = ? AND month = ?''',
            (user_id, selected_month)
        ).fetchone()

        budget_amount = budget_data['amount'] if budget_data else 0

        spent = connection.execute(
            '''SELECT COALESCE(SUM(amount), 0)
               FROM expenses
               WHERE user_id = ?
               AND strftime('%Y-%m', expense_date) = ?''',
            (user_id, selected_month)
        ).fetchone()[0]

        remaining = budget_amount - spent

        percentage = (
            spent / budget_amount * 100
        ) if budget_amount > 0 else 0

        percentage = min(percentage, 100)

        month_label = datetime.strptime(
            selected_month, '%Y-%m'
        ).strftime('%B %Y')

    finally:
        connection.close()

    return render_template(
        'budget.html',
        budget_amount=budget_amount,
        spent=spent,
        remaining=remaining,
        percentage=percentage,
        selected_month=selected_month,
        month_label=month_label
    )
# Daily Notification Scheduler
scheduler = BackgroundScheduler(
    timezone='Asia/Kolkata'
)

scheduler.add_job(
    func=check_all_users_daily_expenses,
    trigger='cron',
    hour=16,
    minute=25,
    id='daily_expense_check',
    replace_existing=True
)

# Download Expenses as Excel
@app.route('/download-excel')
@login_required
def download_excel():

    connection = get_db_connection()
    user_id = session['user_id']

    expenses = connection.execute(
        '''SELECT expense_name, amount, category, expense_date
           FROM expenses
           WHERE user_id = ?
           ORDER BY expense_date DESC''',
        (user_id,)
    ).fetchall()

    connection.close()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Expenses"

    sheet.append(["Expense Name", "Amount", "Category", "Date"])

    for expense in expenses:
        sheet.append([
            expense['expense_name'],
            expense['amount'],
            expense['category'],
            expense['expense_date']
        ])

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="expenses.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
# Download Expenses as PDF
@app.route('/download-pdf')
@login_required
def download_pdf():

    connection = get_db_connection()
    user_id = session['user_id']

    expenses = connection.execute(
        '''SELECT expense_name, amount, category, expense_date
           FROM expenses
           WHERE user_id = ?
           ORDER BY expense_date DESC''',
        (user_id,)
    ).fetchall()

    connection.close()

    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)

    width, height = A4
    y = height - 50

    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(50, y, "Personal Expense Tracker")

    y -= 35
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(50, y, "Expense Report")

    y -= 30
    pdf.setFont("Helvetica-Bold", 10)

    pdf.drawString(50, y, "Expense")
    pdf.drawString(220, y, "Amount")
    pdf.drawString(300, y, "Category")
    pdf.drawString(420, y, "Date")

    y -= 20
    pdf.setFont("Helvetica", 9)

    for expense in expenses:

        if y < 50:
            pdf.showPage()
            y = height - 50
            pdf.setFont("Helvetica", 9)

        pdf.drawString(50, y, str(expense['expense_name'])[:25])
        pdf.drawString(220, y, str(expense['amount']))
        pdf.drawString(300, y, str(expense['category'])[:18])
        pdf.drawString(420, y, str(expense['expense_date']))

        y -= 20

    pdf.save()
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="expenses.pdf",
        mimetype="application/pdf"
    )
print(app.url_map)

# Initialize database  and start the reminder scheduler
setup_user_database()
scheduler.start()

# Start Flask application locally
if __name__ == '__main__':
    app.run(debug=True, use_reloader=False)