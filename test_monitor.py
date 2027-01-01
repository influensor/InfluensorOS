import time
import random
import subprocess
from engine.post_monitor.monitor import PostMonitor
usernames = [
    "_thecosmicvoid",
    "aanmolsharma__",
    "ashishydv.in",
    "bite.me.up",
    "aesthetic.viren",
    "choreographer_akash",
    "djdynameets",
    "eternalbright.in",
    "faizaansofficial",
    "ifbbprojyotigupta",
    "imagemakerclicks",
    "itsriionly",
    "laa_belle_salon",
    "lipika_maheshwari",
    "ls_beautysalon_and_makeover",
    "muralisa_i",
    "nasuschauhan",
    "nightwalkerstheband",
    "pavanpatil0055",
    "ria_fashionblogger",
    "shivanisharmafoundation",
    "themona_diary",
    "thesomufied",
    "theumangblog",
    "trishachatterjee09",
    "truptitrends",
    "vanitas_payal_beauty999",
    "vickygetfit",
    "wander_bites_duo",
    "wearstrangers",
    "worldspassport"
 ]

monitor = PostMonitor(headless=True)
results = monitor.check_multiple(usernames, limit=12)
monitor.close()
for username, posts in results.items():
    if posts:
        print(f"New posts for {username}:")
        for post in posts:
            print(post)
    else:
        print(f"No new posts for {username}")

time.sleep(random.uniform(1, 10))

# =========================================
# AI COMMENT GENERATION
# =========================================
try:
    print("\n[AI] Starting ""comment generation...")
    subprocess.run(["python","ai_comments.py"])
except Exception as e:
    print(f"[AI] generator failed: {e}")
