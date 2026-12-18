@echo off
cd /d "%~dp0.."
echo Sending a test email...
docker compose exec -T api python -c "from app.services.email import deliver, OutgoingEmail; from app.core.config import get_settings as g; s=g(); deliver(OutgoingEmail(to=s.smtp_user, subject='FlowPilot test email', text='Real email delivery from FlowPilot is working.')); print('TEST EMAIL SENT to', s.smtp_user, 'via', s.smtp_host)" > logs\test-email.log 2>&1
echo Done.
timeout /t 3 >nul
