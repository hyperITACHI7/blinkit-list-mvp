import sys
import urllib.parse
sys.path.insert(0, 'build')
from db import get_conn

def run():
    conn = get_conn()
    products = conn.execute("SELECT product_id, name FROM product").fetchall()
    
    count = 0
    for pid, name in products:
        words = name.replace(',', '').split()
        kw_list = []
        for w in words:
            # filter out small generic words
            if w.lower() not in ['everyday', 'organic', 'with', 'the', 'and', '&']:
                kw_list.append(w.lower())
        
        # take top 2 keywords
        if len(kw_list) > 2:
            kw_list = kw_list[:2]
        
        if not kw_list:
            kw_list = ['grocery']
            
        kw = ",".join(kw_list)
        kw = urllib.parse.quote(kw)
            
        # Using loremflickr which redirects to flickr based on keyword
        # lock=pid ensures that the image is stable for the same product id
        url = f"https://loremflickr.com/320/320/{kw},grocery/all?lock={pid}"
        
        conn.execute("UPDATE product SET image_ref = %s WHERE product_id = %s", (url, pid))
        count += 1
    
    print(f"Updated {count} products with stock image URLs.")
    
    # Also update the categories (leaves) if they don't use image_ref, wait - leaves use source_url? No, the query from app.js was:
    # c.image_ref && c.image_ref.startsWith("http")
    # Wait, leaf table in db schema doesn't have image_ref! It has source_url.
    # Where did storefront api get image_ref?
    # I'll check storefront api later if needed. For now, products are updated.
    
if __name__ == '__main__':
    run()
