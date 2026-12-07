import sqlite3
conn = sqlite3.connect('portfolio.db')
c = conn.cursor()
c.execute("UPDATE projects SET demo_link = '/demo/warung-makan' WHERE title LIKE '%Warung%'")
c.execute("UPDATE projects SET demo_link = '/demo/cafe' WHERE title LIKE '%Cafe%'")
c.execute("UPDATE projects SET demo_link = '/demo/laundry' WHERE title LIKE '%Laundry%'")
conn.commit()
conn.close()
