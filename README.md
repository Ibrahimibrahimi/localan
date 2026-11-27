# LanShare

A light, clean file / note / link sharing server for your local network.

## Run
    pip install -r requirements.txt
    python app.py

Open the "On your network" address printed in the terminal from any device on the same Wi-Fi.
The first account you create becomes the admin (can delete anything).

## Notes
- Files live in `uploads/`, data in `lanshare.db`.
- Change port: `PORT=8080 python app.py`
- The UI loads DaisyUI/Tailwind from a CDN, so devices need internet on first load.
- If other devices can't connect, allow Python/port 5000 through your firewall.
- This is for trusted home/office networks. Don't expose it to the internet.
