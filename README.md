# Payment Entry Pro · V14

A Flask and SQLite ledger for recording payments, bank and cash balances, customers and reports. The public demo has example figures. New user accounts start with an empty cash book. The system records transactions manually and cannot move money or verify a bank transfer.

## Windows पर शुरुआत

1. ZIP को **नए फ़ोल्डर** में Extract All करें। पुराने प्रोजेक्ट और उसके बैकअप को अलग रखें।
2. Python 3.12 और इंटरनेट कनेक्शन के साथ `setup.bat` चलाएँ। यह प्रोजेक्ट का अपना Python environment बनाता है। अलग से pip कमांड चलाने की ज़रूरत नहीं है।
3. अगर पुराने V10.2 का डेटा चाहिए तो **पहली बार start करने से पहले** नीचे दिए गए इम्पोर्ट के चरण पूरे करें।
4. `start.bat` चलाएँ। ब्राउज़र में [होमपेज](http://127.0.0.1:5000/) खुलेगा। ऐप चलने तक काली विंडो खुली रखें। बंद करने के लिए Ctrl+C दबाएँ।
5. यूज़र के लिए Create account से रजिस्टर करें, फिर Sign in से लॉगिन करें। [एडमिन लॉगिन](http://127.0.0.1:5000/admin/login) के लिए यूज़रनेम `admin` है। नई इंस्टॉलेशन का अस्थायी पासवर्ड पहली बार सर्वर विंडो में दिखता है। पहली बार लॉगिन के बाद उसे बदलें। पासवर्ड किसी से शेयर न करें।

### पुराने डेटा के लिए

- पुराने सर्वर को बंद करें। उसका पूरा फ़ोल्डर और डेटाबेस अलग जगह कॉपी करके रखें।
- नए फ़ोल्डर में setup के बाद `import_old_data.bat` चलाएँ। पुराने प्रोजेक्ट का वह फ़ोल्डर चुनने के लिए उसका पूरा पाथ पेस्ट करें जिसमें `run.py` और `instance` हैं।
- यह पुराने `instance/payment_system.db` की SQLite कॉपी और मान्य फ़ोटो व वीडियो फ़ाइलें लाता है। पुराना फ़ोल्डर नहीं बदलता। यह टूल किसी मौजूदा डेटाबेस को ओवरराइट नहीं करता। अगर नई ऐप पहले खोल ली थी, तो ZIP को किसी दूसरे खाली फ़ोल्डर में निकालकर दोबारा शुरू करें।
- पुराने अकाउंट और पहले से बदले हुए पासवर्ड बरकरार रहते हैं। अगर पुरानी डिफ़ॉल्ट एडमिन लॉगिन अब भी पहली बार पासवर्ड बदलने का इंतज़ार कर रही थी, तो कंसोल में नया अस्थायी पासवर्ड मिलेगा।
- नया सर्वर शुरू करके रिकॉर्ड की संख्या, बैंक और कैश बैलेंस का मिलान करें। पुराने बैकअप, कस्टम सर्वर सेटिंग और सेशन की कॉपी अपने आप नहीं होती।

### रोज़ के काम

- **New payment** में Credit या Debit चुनें। Cash अपने आप कैश बुक में जाता है। UPI, Paytm और Cheque के लिए पहले Bank accounts में बैंक जोड़ें। चेक का नंबर ज़रूरी है।
- उसी नाम के ग्राहकों का अंतर बनाए रखने के लिए Saved customer चुनें। पुराने बिना ID के रिकॉर्ड ग्राहक के नाम से मिलते हैं।
- **Overview** में 7D, 30D और 90D की गणना आज सहित पिछले दिनों की है। Total balance सभी सक्रिय खातों का वर्तमान बैलेंस है। इसमें पहले से दर्ज भविष्य की तारीख वाली एंट्री भी गिनी जाती है। एक ही बैंक में पुरानी तारीख की एंट्री बदलने पर अगली एंट्रियों का रनिंग बैलेंस भी बदलता है।
- **Transactions** में फ़िल्टर लगाने के बाद Export से Excel, CSV, PDF या प्रिंट चुनें। PDF में कुछ कॉलम संक्षिप्त हैं। सभी नोट्स और पूरे विवरण के लिए Excel या CSV इस्तेमाल करें। PDF में विशेष लिपियों के लिए फ़ॉन्ट सपोर्ट सीमित है। हिन्दी टेक्स्ट के लिए Print या Excel चुनें।
- **Ctrl+K** से पेज, ग्राहक, बैंक या पेमेंट खोजें। एडमिन अपने पैनल में यूज़र भी खोज सकता है। चाँद वाले बटन से थीम बदलती है।
- **Finance tools** में Reminders और Reconciliation हैं। रिमाइंडर ऐप के अंदर दिखते हैं। भुगतान अपने आप दर्ज नहीं होता।
- **Invoices, GST worksheets, registers और journal** अलग रिकॉर्ड रखते हैं। इनसे बैंक बैलेंस नहीं बदलता। GST worksheet एक आंतरिक गणना है। QR का काम रिकॉर्ड का ID दिखाना है।
- एडमिन **Users** में अकाउंट का एक्सेस बदल सकता है। Archive करने पर एंट्रियाँ बनी रहती हैं। **Brand & access** में लोगो, रंग, रजिस्ट्रेशन और मेंटेनेंस बदले जा सकते हैं। नए वीडियो को चलाने से पहले Publish करें। ब्राउज़र के हिसाब से साउंड वाले वीडियो का ऑटोप्ले रुक सकता है। Reduced motion चालू होने पर बैकग्राउंड वीडियो और पार्टिकल्स बंद रहते हैं।

## Local operation

The tested environment used Python 3.12. The Windows setup also looks for installed 3.11, 3.13 and 3.14 interpreters. From a terminal in the extracted project, these commands work on Linux and macOS.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

For a local admin password reset, stop the server and use `.venv\Scripts\python.exe reset_admin.py` on Windows. Enter a new password twice. This requires filesystem access on the computer holding the database.

- The default server listens on loopback port 5000. `start_mobile.bat` explicitly enables LAN access. Only use it on a private network you control. Browse to the PC's Wi-Fi IPv4 address on port 5000 from the same network. The local server uses HTTP. Do not expose it to the public internet.
- The default SQLite file is in `instance/payment_system.db`. A timestamped snapshot of an existing database is taken before startup schema checks. The admin can take additional snapshots from Backups. Keep separate copies of the database and `app/static/uploads`. Backups contain all users' records and password hashes. Store them privately and review disk usage.
- Before restore, stop other users and downloads. Restore replaces the entire database with a selected local snapshot. A pre-restore copy is taken first. Restart after restoring and verify the results. The built-in backup, import and restore features target local SQLite.
- Keep the instance directory private. For a hosted installation provide a persistent database and media storage, a stable `SECRET_KEY`, and set `INITIAL_ADMIN_PASSWORD` before the first launch to avoid a random password in startup logs. Enable `HTTPS_ONLY=1` behind HTTPS. Use an appropriate application server and review access, backup and recovery settings before exposing business data. This package has not been deployed.
- To run the integration tests inside the environment use `python -m unittest discover -s tests -v`. The suite uses temporary SQLite files.
- Front-end dependencies are bundled under `app/static/vendor` with their license files. The server uses local calendar dates for reports. Audit timestamps are stored in UTC.
