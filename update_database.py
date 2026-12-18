
import sqlite3

connection = sqlite3.connect('expenses.db')
cursor = connection.cursor()

# Add user_id to expenses table
columns = [
    row[1] for row in cursor.execute(
        "PRAGMA table_info(expenses)"
    ).fetchall()
]

if 'user_id' not in columns:
    cursor.execute(
        "ALTER TABLE expenses ADD COLUMN user_id INTEGER"
    )

# Add user_id to budgets table
columns = [
    row[1] for row in cursor.execute(
        "PRAGMA table_info(budgets)"
    ).fetchall()
]

if 'user_id' not in columns:
    cursor.execute(
        "ALTER TABLE budgets ADD COLUMN user_id INTEGER"
    )

connection.commit()
connection.close()

print("Database updated successfully!")
