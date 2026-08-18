# Optiwave Tracker

Optiwave Tracker is a multi-agent Python system designed to track competitor updates (WP Rocket, NitroPack, FlyingPress, LiteSpeed, Perfmatters, W3 Total Cache) and send email notifications.

## 🚀 Final Configuration Steps

To make things work and enable the email notifications, you must configure your Gmail App Password.

### 1. Configure the `.env` file
1. Open the `.env` file in the root of this project.
2. Generate a **Gmail App Password**:
   - Go to your Google Account -> **Security**.
   - Make sure **2-Step Verification** is turned ON.
   - Go to **App Passwords** (often at the bottom of the 2-Step Verification page, or search for it).
   - Generate a new password (select "Other", name it "Optiwave Tracker").
3. Paste the 16-digit code into your `.env` file:
```env
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=massilattaf04@gmail.com
SMTP_PASS=your_16_digit_app_password_here
TO_EMAIL=massilattaf04@gmail.com
```

### 2. Run the Tracker
If the tracker isn't already running, open PowerShell in this folder and run:
```powershell
.\venv\Scripts\Activate.ps1
python main.py
```

The system will now run in the background and check for new competitor updates every hour!
