# Satan Chat

Pure chat website. No agent, no system prompt.

## Run on GitHub Codespaces
1. Open this repo -> green **Code** button -> **Codespaces** tab -> **Create codespace**
2. In the terminal: `npm install`
3. Then: `node server.js`
4. A popup says port 3000 is available -> **Open in Browser**
5. To open on your phone: Ports tab -> right-click port 3000 -> **Port Visibility -> Public** -> copy the link

Note: Codespace stops after 30 minutes idle. Restart it and run `node server.js` again. The link changes each time.

## Run on Termux (phone)
`npm install puppeteer-core` then `node server.js`, open http://localhost:3000
