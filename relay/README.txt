Imago photo relay
=================
The small public web app behind the QR code. Phones send a photo here; the computer running the show collects it.
Phones never need to reach your laptop, so venue Wi-Fi does not matter.

Put it on Heroku (once, about five minutes; needs the Heroku CLI and git)
-----------------------------------------------------------------------
Open a terminal in this "relay" folder and run, one line at a time:

    git init
    git add .
    git commit -m "Imago photo relay"
    heroku login
    heroku create
    heroku config:set RELAY_KEY=choose-a-long-random-phrase
    git push heroku HEAD:main

"heroku create" prints your address, like https://sleepy-river-12345.herokuapp.com
Check it: open that address + /health in a browser. It should say {"ok": true, ...}

Tell the show about it
----------------------
Add these two lines to the .env file next to server.py (same phrase as above), then start the app again:

    RELAY_URL=https://sleepy-river-12345.herokuapp.com
    RELAY_KEY=choose-a-long-random-phrase

The QR code on the slide now points at the relay. If the key or address is wrong, the slide says so under the code.

Good to know
------------
- Photos wait in the relay's memory only, for a second or two, and are removed when collected. Nothing is stored.
- Run one web dyno (the default). Two would split the photos between them.
- An Eco dyno sleeps after 30 minutes without visitors; the show wakes it by asking for photos every second or two.
  Open the show a minute before you present.
- snap.html here is a copy of public/snap.html. tools/build_show.py refreshes the copy.
