import sqlite3

connection = sqlite3.connect('expenses.db')
cursor = connection.cursor()

# Check existing users table columns
columns = [
    row[1] for row in cursor.execute(
        "PRAGMA table_info(users)"
    ).fetchall()
]

# Add email column if it does not exist
if 'email' not in columns:

    cursor.execute(
        "ALTER TABLE users ADD COLUMN email TEXT"
    )

    print("Email column added successfully!")

else:
    print("Email column already exists.")

# Prevent duplicate email addresses
cursor.execute('''
    CREATE UNIQUE INDEX IF NOT EXISTS
    unique_user_email
    ON users(email)
    WHERE email IS NOT NULL AND email != ''
''')

connection.commit()
connection.close()

print("Email database update completed!")