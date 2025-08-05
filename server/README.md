# ⚾ Baseball Pitch Tagging App - Setup Instructions

## 📁 Project Structure

Create the following folder structure:

```
baseball-pitch-tagger/
├── server.js
├── package.json
├── pitch-stats.json (auto-generated)
└── public/
    ├── index.html (redirect to admin)
    ├── admin.html (tagging interface)
    └── broadcast.html (receiver view)
```

## 🚀 Setup Instructions

### 1. Create Project Directory
```bash
mkdir baseball-pitch-tagger
cd baseball-pitch-tagger
```

### 2. Initialize Project
```bash
npm init -y
```

### 3. Install Dependencies
```bash
npm install express ws
npm install --save-dev nodemon
```

### 4. Create Files
- Copy `server.js` to the root directory
- Copy `package.json` to the root directory
- Create `public/` folder
- Copy the admin HTML as `public/admin.html`
- Copy the broadcast HTML as `public/broadcast.html`

### 5. Create Index Redirect (Optional)
Create `public/index.html`:
```html
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta http-equiv="refresh" content="0; url=/admin.html">
    <title>Baseball Pitch Tagger</title>
</head>
<body>
    <p>Redirecting to admin interface...</p>
    <p><a href="/admin.html">Admin Interface</a></p>
    <p><a href="/broadcast.html">Broadcast View</a></p>
</body>
</html>
```

## 🎮 Usage Instructions

### 1. Start the Server
```bash
npm start
```

### 2. Access the Application
- **Admin Interface**: `http://your-ip:3000/admin.html`
- **Broadcast View**: `http://your-ip:3000/broadcast.html`

### 3. Keyboard Controls (Admin Interface)
- **Pitch Types**: Press single keys to select
  - `F` → Fastball
  - `4` → 4-Seam
  - `2` → 2-Seam
  - `1` → 1-Seam
  - `S` → Sinker
  - `L` → Slider
  - `P` → Splitter
  - `C` → Cutter
  - `U` → Curveball
  - `H` → Changeup
  - `K` → Knuckleball
  - `O` → Other

- **Navigation**:
  - `TAB` → Move between MPH and RPM fields
  - `ENTER` → Submit pitch (clears form, refocuses on MPH)

### 4. Features
- ✅ Real-time pitch broadcasting via WebSocket
- ✅ Automatic min/max tracking for each pitch type
- ✅ Generate formatted messages for coaches
- ✅ Copy to clipboard functionality
- ✅ Auto-reconnect on connection loss
- ✅ Sound confirmations
- ✅ Responsive design
- ✅ Keyboard-first operation

## 🔧 Network Setup

### For Wi-Fi Hotspot Broadcasting:
1. Start your computer's Wi-Fi hotspot
2. Connect other devices to the same network
3. Share the network IP address (shown in server console)
4. Access `http://[IP]:3000/admin.html` for tagging
5. Access `http://[IP]:3000/broadcast.html` for viewing

### For Local Network:
1. Ensure all devices are on the same Wi-Fi network
2. Note the IP address shown in the server console
3. Share that IP with other users

## 📊 Data Persistence

- Stats are automatically saved to `pitch-stats.json`
- Data persists between server restarts
- Use "Clear All Stats" to reset and start fresh

## 🎯 Workflow

1. **Tagger**: Opens admin interface, selects pitch type with keyboard
2. **Tagger**: Enters MPH and RPM values, presses ENTER
3. **System**: Broadcasts data instantly to all connected devices
4. **Viewers**: See live updates on broadcast interface
5. **Coach**: Requests stats message, tagger generates and copies to clipboard

## 🔧 Troubleshooting

### Connection Issues:
- Check firewall settings
- Ensure all devices are on the same network
- Try restarting the server

### Performance:
- Server handles multiple concurrent connections
- Auto-reconnect prevents missed pitches
- Lightweight design works on older devices

## 📱 Mobile Compatibility

- Admin interface works on tablets/phones
- Broadcast view optimized for all screen sizes
- Touch-friendly controls with keyboard support