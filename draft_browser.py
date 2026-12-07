"""Open ONE approved listing and prepare a draft. Never clicks Send or presses Enter."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent


def canonical(value):
    u = urlsplit(value)
    match = re.fullmatch(r'/marketplace/item/(\d+)/?', u.path)
    if u.scheme == 'https' and u.netloc.lower() in ('facebook.com','www.facebook.com','m.facebook.com') and match:
        return 'https://www.facebook.com/marketplace/item/' + match[1] + '/'
    return None


def prepare(page, message):
    # Intentionally conservative. Do not click any control that could send the
    # prefilled Marketplace inquiry, and never guess from screen coordinates.
    selectors = [
        'textarea[aria-label="Message" i]:visible',
        'textarea[aria-label="Message seller" i]:visible',
        'textarea[placeholder="Message" i]:visible',
        'textarea[placeholder="Send a message" i]:visible',
        '[role="textbox"][aria-label="Message" i]:visible',
        '[role="textbox"][aria-label="Message seller" i]:visible',
        '[contenteditable="true"][aria-label="Message" i]:visible',
        '[contenteditable="true"][aria-label="Message seller" i]:visible',
    ]
    candidates = page.locator(','.join(selectors))
    if candidates.count() != 1:
        return False
    box = candidates.first
    if not box.is_editable():
        return False
    box.fill(message, timeout=5000)
    return True


def main():
    from playwright.sync_api import sync_playwright
    data = json.load(sys.stdin)
    target = canonical(str(data.get('url','')))
    message = str(data.get('message',''))
    if not target or not message.strip() or len(message) > 5000:
        raise ValueError('A valid individual listing and message are required.')
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(BASE/'facebook_profile'), headless=False)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            print('Opening the selected listing in a visible browser. No send action will occur.', flush=True)
            page.goto(target, wait_until='domcontentloaded', timeout=60000)
            page.wait_for_timeout(1500)
            body = page.locator('body').inner_text(timeout=10000)
            if re.search(r'/login|/checkpoint|/challenge', page.url) or re.search(r'confirm (?:your identity|you.re human)|temporarily blocked|captcha|log in to continue|access denied', body, re.I):
                print('Facebook requires login or has restricted access. No bypass or draft fill attempted.', flush=True)
                return
            if canonical(page.url) != target:
                print('Listing changed or redirected. No draft fill attempted.', flush=True)
                return
            try:
                if prepare(page, message):
                    print('Draft pasted into the selected listing’s message field. Review it and send yourself if desired.', flush=True)
                else:
                    print('Could not uniquely identify an editable seller message field. Paste the copied draft manually. Nothing was sent.', flush=True)
            except Exception:
                print('Could not fill the message field. Paste manually. Nothing was sent.', flush=True)
            print('Close the visible browser when you finish reviewing this listing.', flush=True)
            while ctx.pages:
                try:
                    ctx.pages[0].wait_for_timeout(1000)
                except Exception:
                    break
        finally:
            try: ctx.close()
            except Exception: pass
    print('Draft browser closed. Confirm contact history only if you actually sent the message.', flush=True)


if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print(f'Draft browser failed: {type(exc).__name__}: {exc}', flush=True)
        sys.exit(1)
