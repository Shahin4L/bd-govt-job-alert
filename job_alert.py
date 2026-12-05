import os, sys, requests

API_KEY = os.environ["ANTHROPIC_API_KEY"]
TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"]
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")

PROMPT = """আজকের তারিখ: {today} (বাংলাদেশ সময়)।
ওয়েব সার্চ করে বাংলাদেশের সরকারি/আধা-সরকারি চাকরির সেই সার্কুলারগুলো খুঁজে বের করো যেগুলো
গত ২৪-৪৮ ঘণ্টায় নতুন প্রকাশিত হয়েছে এবং যেগুলোতে গ্রেড ৬ থেকে ১০ (বেতন স্কেল ২০১৫ অনুযায়ী) পদ আছে।
সোর্স: alljobs.teletalk.com.bd, *.teletalk.com.bd সাবডোমেইন, প্রতিষ্ঠানের অফিসিয়াল সাইট, bdjobs.com, বিপিএসসি, সংবাদপত্রের চাকরির পাতা।

প্রতিটি সার্কুলারের জন্য দাও:
- প্রতিষ্ঠানের নাম
- পদের নাম ও গ্রেড (গ্রেড ৬-১০ এর মধ্যে যেগুলো)
- পদসংখ্যা
- আবেদন শুরুর তারিখ ও সময়
- আবেদনের শেষ তারিখ ও সময়
- আবেদনের লিংক এবং সার্কুলারের লিংক

নিয়ম:
- গ্রেড নিশ্চিত না হলে "গ্রেড অনিশ্চিত" লিখে আলাদা ভাগে রাখো।
- যে তথ্য পাওনি সেখানে "পাওয়া যায়নি" লিখো, অনুমান করো না।
- শেষে আলাদা করে "শিগগির শেষ হচ্ছে" ভাগে আগের চলমান সার্কুলারগুলোর মধ্যে ৭ দিনের মধ্যে ডেডলাইন আছে এমনগুলো দাও।
- কোনো নতুন সার্কুলার না পেলে সেটাই বলো।
- আউটপুট সহজ বাংলা প্লেইন টেক্সটে, কোনো মার্কডাউন চিহ্ন (*, #, _) ছাড়া। লিংক পুরো URL আকারে।
"""

def ask_claude():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Dhaka")).strftime("%d %B %Y")
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": MODEL, "max_tokens": 4000,
              "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 15}],
              "messages": [{"role": "user", "content": PROMPT.format(today=today)}]},
        timeout=300)
    r.raise_for_status()
    return "\n".join(b["text"] for b in r.json()["content"] if b["type"] == "text").strip()

def send_telegram(text):
    for i in range(0, len(text), 3900):
        resp = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            json={"chat_id": TG_CHAT, "text": text[i:i+3900],
                  "disable_web_page_preview": True}, timeout=60)
        resp.raise_for_status()

if __name__ == "__main__":
    try:
        send_telegram("📋 আজকের সরকারি চাকরির সার্কুলার (গ্রেড ৬-১০)\n\n" + ask_claude())
    except Exception as e:
        send_telegram(f"⚠️ জব অ্যালার্ট স্ক্রিপ্টে সমস্যা: {e}")
        sys.exit(1)
