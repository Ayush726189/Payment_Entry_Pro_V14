"""Local launcher. Keep the LAN option off unless explicitly requested."""
import os
from app import create_app

app = create_app()

if __name__ == '__main__':
    from threading import Timer
    import webbrowser
    port = int(os.environ.get('PORT', 5000))
    if os.environ.get('OPEN_BROWSER') == '1':
        Timer(1.5, webbrowser.open, args=[f'http://127.0.0.1:{port}/']).start()
    app.run(debug=False, use_reloader=False,
            host='0.0.0.0' if os.environ.get('PAYMENT_LAN') == '1' else '127.0.0.1',
            port=port)
