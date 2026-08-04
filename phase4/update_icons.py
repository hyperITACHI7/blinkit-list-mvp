import sys
import urllib.parse
sys.path.insert(0, 'build')
from db import get_conn

def make_svg(emoji, bg_color):
    # A sleek, rounded square with a subtle gradient and a centered emoji
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <defs>
            <linearGradient id="grad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" style="stop-color:{bg_color};stop-opacity:1" />
                <stop offset="100%" style="stop-color:{bg_color};stop-opacity:0.8" />
            </linearGradient>
        </defs>
        <rect width="100" height="100" fill="url(#grad)" />
        <text x="50" y="65" font-size="45" text-anchor="middle" font-family="sans-serif">{emoji}</text>
    </svg>"""
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg)

CAT_MAP = {
    'Automotive': ('🚗', '#64748b'),
    'Baby care': ('🍼', '#f472b6'),
    'Beauty & cosmetics': ('💄', '#ec4899'),
    'Beverages': ('🥤', '#38bdf8'),
    'Dairy & breakfast': ('🥛', '#fbbf24'),
    'Electronics accessories': ('🎧', '#a855f7'),
    'Fashion & accessories': ('👕', '#f43f5e'),
    'Fruits & vegetables': ('🥬', '#10b981'),
    'Grocery & staples': ('🌾', '#eab308'),
    'Household essentials': ('🧽', '#0ea5e9'),
    'Personal care': ('🧴', '#2dd4bf'),
    'Pet care': ('🐾', '#f97316'),
    'Pharmacy & wellness': ('💊', '#14b8a6'),
    'Pop culture & fandom': ('🦸', '#8b5cf6'),
    'Ready to eat': ('🍜', '#ef4444'),
    'Sauces & condiments': ('🥫', '#dc2626'),
    'Snacks & munchies': ('🥨', '#f59e0b'),
    'Stationery & office': ('📎', '#6b7280'),
}

def run():
    conn = get_conn()
    products = conn.execute(
        "SELECT p.product_id, l.l1 FROM product p JOIN leaf l ON p.leaf_id = l.leaf_id"
    ).fetchall()
    
    count = 0
    for pid, l1 in products:
        emoji, color = CAT_MAP.get(l1, ('🛒', '#16a34a'))
        svg_url = make_svg(emoji, color)
        conn.execute("UPDATE product SET image_ref = %s WHERE product_id = %s", (svg_url, pid))
        count += 1
        
    print(f"Updated {count} products with themed category SVGs.")
    
    # Let's also update the categories themselves if they are displayed
    leaves = conn.execute("SELECT leaf_id, l1 FROM leaf").fetchall()
    l_count = 0
    for lid, l1 in leaves:
        emoji, color = CAT_MAP.get(l1, ('🛒', '#16a34a'))
        svg_url = make_svg(emoji, color)
        # Note: the UI code checks if image_ref starts with http. We need to make sure data: works.
        # Actually in app.js: c.image_ref && c.image_ref.startsWith("http")
        # I should change app.js to just check if it's truthy, or I can update app.js to accept data: URIs.
        # Wait, the prompt says no images for categories, only items. I'll just do items.
        pass

if __name__ == '__main__':
    run()
