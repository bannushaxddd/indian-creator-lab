# Keys: YouTube + Instagram only

No Reddit. No credit card. YouTube is already working. Instagram is the remaining login.

---

## YouTube Data API v3 (done if `python -m src doctor` says OK)

1. https://console.cloud.google.com/projectcreate
2. **Best link:** https://console.cloud.google.com/flows/enableapi?apiid=youtube.googleapis.com
3. Create key: https://console.cloud.google.com/apis/credentials → API key  
   Restrict to **YouTube Data API v3** only. Application restriction: **None**.

```powershell
python -m src set-key youtube AIzaSyPASTE_KEY
python -m src youtube
```

---

## Instagram Graph API (this is what you still need)

Instagram does not give a simple public API key like YouTube. You use a **Meta user token** from an Instagram **Creator/Business** account linked to a Facebook Page. That token can then read **other public professional accounts** (likes, comments, views, captions) via Business Discovery.

### Click these

1. Switch your Instagram to professional (Creator is fine)  
   https://help.instagram.com/502981923235522

2. In Instagram/Facebook settings, **link that IG account to a Facebook Page** you admin.

3. Create a Meta app (choose **Business**)  
   https://developers.facebook.com/apps/creation/

4. In the app, add products:
   - **Instagram**
   - **Facebook Login for Business**

5. Easiest token — Graph API Explorer  
   https://developers.facebook.com/tools/explorer/
   - Select your app
   - Add permissions: `instagram_basic`, `pages_show_list`, `pages_read_engagement`
   - **Generate Access Token** → allow the Page and Instagram
   - Copy the token

Official docs:  
https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/get-started  

Business Discovery (other creators):  
https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery

### Save and collect

```powershell
cd C:\Users\Admin\indian-creator-analytics
.\.venv\Scripts\Activate.ps1
python -m src set-key instagram PASTE_THE_TOKEN
python -m src instagram
streamlit run app/dashboard.py
```

`set-key instagram` auto-detects your IG professional account id.

### Honest limits

- Works on **public Creator/Business** accounts only (the 100-handle watchlist).
- In **Development** mode Meta may only allow accounts that have a role on your app. If collect fails with permission errors, add a tester or submit App Review for `instagram_basic`.
- Explorer tokens expire (hours). For a 60-day token, exchange it using your app id + secret (see Meta “long-lived token”).
- Instagram does not give competitor **reach/saves/shares** — only public like/comment/view counts.

---

## After both work

```powershell
python -m src doctor
python -m src youtube
python -m src instagram
python -m src analyze
streamlit run app/dashboard.py
```
