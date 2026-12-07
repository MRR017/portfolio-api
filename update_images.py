import sqlite3
conn = sqlite3.connect('portfolio.db')
c = conn.cursor()
try:
    c.execute('ALTER TABLE projects ADD COLUMN image_url TEXT DEFAULT ""')
except Exception as e:
    pass
c.execute("UPDATE projects SET image_url = '/images/warung.jpg' WHERE title LIKE '%Warung%'")
c.execute("UPDATE projects SET image_url = '/images/cafe.jpg' WHERE title LIKE '%Cafe%'")
c.execute("UPDATE projects SET image_url = '/images/laundry.jpg' WHERE title LIKE '%Laundry%'")
conn.commit()
conn.close()
