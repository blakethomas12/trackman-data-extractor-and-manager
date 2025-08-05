// server.js
const express = require('express');
const WebSocket = require('ws');
const http = require('http');
const path = require('path');
const fs = require('fs');
const os = require('os');

const app = express();
const server = http.createServer(app);
const wss = new WebSocket.Server({ server });

// In-memory stats storage
let pitchStats = {};

// Pitch type mappings
const pitchTypes = {
  'f': 'Fastball',
  '4': '4-Seam',
  '2': '2-Seam',
  '1': '1-Seam',
  's': 'Sinker',
  'l': 'Slider',
  'p': 'Splitter',
  'c': 'Cutter',
  'u': 'Curveball',
  'h': 'Changeup',
  'k': 'Knuckleball',
  'o': 'Other'
};

// Serve static files
app.use(express.static(path.join(__dirname, 'public')));
app.use(express.json());

// Route for root path
app.get('/', (req, res) => {
  res.sendFile(path.join(__dirname, 'index.html'));
});

// Route for admin interface
app.get('/admin.html', (req, res) => {
  res.sendFile(path.join(__dirname, 'admin.html'));
});

// Route for broadcast view
app.get('/broadcast.html', (req, res) => {
  res.sendFile(path.join(__dirname, 'broadcast.html'));
});

app.get('/tagging.html', (req, res) => {
  res.sendFile(path.join(__dirname, 'tagging.html'));
});

// API endpoints
app.get('/api/stats', (req, res) => {
  res.json(pitchStats);
});

app.post('/api/pitch', (req, res) => {
  const { pitchType, mph, rpm } = req.body;
  
  if (!pitchType || !mph || !rpm) {
    return res.status(400).json({ error: 'Missing required fields' });
  }

  const pitchName = pitchTypes[pitchType] || 'Unknown';
  
  // Update stats
  if (!pitchStats[pitchType]) {
    pitchStats[pitchType] = {
      name: pitchName,
      minMPH: mph,
      maxMPH: mph,
      minRPM: rpm,
      maxRPM: rpm,
      count: 0,
      pitches: []
    };
  }
  
  const stats = pitchStats[pitchType];
  stats.minMPH = Math.min(stats.minMPH, mph);
  stats.maxMPH = Math.max(stats.maxMPH, mph);
  stats.minRPM = Math.min(stats.minRPM, rpm);
  stats.maxRPM = Math.max(stats.maxRPM, rpm);
  stats.count++;
  const pitch = {number: stats.count, mph, rpm}
  stats.pitches.push(pitch)

  const pitchData = {
    pitchType,
    pitchName,
    mph,
    rpm,
    timestamp: new Date().toISOString()
  };

  // Broadcast to all WebSocket clients
  wss.clients.forEach(client => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(JSON.stringify({
        type: 'pitch',
        data: pitchData,
        stats: pitchStats
      }));
    }
  });

  // Optional: Save to file
  try {
    fs.writeFileSync('pitch-stats.json', JSON.stringify(pitchStats, null, 2));
  } catch (err) {
    console.error('Error saving stats:', err);
  }

  res.json({ success: true, data: pitchData, stats: pitchStats });
});

app.post('/api/speed', (req, res) => {
  const { mph } = req.body;

  if(!mph){
     return res.status(400).json({ error: 'Missing required fields' });
  }

   // Broadcast to all WebSocket clients
  wss.clients.forEach(client => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(JSON.stringify({
        type: 'speed',
        data: { mph },
      }));
    }
  });

  res.json({ success: true, data: { mph } });
});

app.post('/api/generate-message', (req, res) => {
  const { pitcherName } = req.body;
  
  if (!pitcherName) {
    return res.status(400).json({ error: 'Pitcher name required' });
  }

  const usedPitches = Object.keys(pitchStats).filter(key => pitchStats[key].count > 0);
  
  if (usedPitches.length === 0) {
    return res.json({ message: `${pitcherName}: No pitches recorded yet` });
  }

  const pitchDescriptions = usedPitches.map(key => {
    const stats = pitchStats[key];
    const shortName = getShortName(stats.name);
    return `${shortName} - ${stats.minMPH}-${stats.maxMPH}, ${stats.minRPM}-${stats.maxRPM}`;
  });

  // Use \r\n for Windows compatibility and better copy/paste behavior
  const message = pitcherName + '\r\n' + pitchDescriptions.join('\r\n');
  
  res.json({ message });
});

// Clear stats endpoint
app.post('/api/clear-stats', (req, res) => {
  pitchStats = {};
  try {
    fs.writeFileSync('pitch-stats.json', JSON.stringify(pitchStats, null, 2));
  } catch (err) {
    console.error('Error clearing stats:', err);
  }
  
  // Broadcast clear to all clients
  wss.clients.forEach(client => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(JSON.stringify({
        type: 'clear',
        stats: pitchStats
      }));
    }
  });
  
  res.json({ success: true });
});

function getShortName(pitchName) {
  const shortNames = {
    'Fastball': 'FB',
    '4-Seam': '4FB',
    '2-Seam': '2FB',
    '1-Seam': '1FB',
    'Sinker': 'SNK',
    'Slider': 'SL',
    'Splitter': 'SP',
    'Cutter': 'CT',
    'Curveball': 'CB',
    'Changeup': 'CH',
    'Knuckleball': 'KN',
    'Other': 'OT'
  };
  return shortNames[pitchName] || pitchName;
}

// Add these new API endpoints to your server.js file (around line 120 after the existing endpoints)
// Replace the existing /api/ocr_data endpoint in your server.js file with this updated version

app.post('/api/ocr_data', (req, res) => {
  const { mph, rpm, horzBreak, vertBreak, pitchType } = req.body;
  
  // Validate required fields
  if (!mph || !rpm) {
    return res.status(400).json({ error: 'MPH and RPM are required fields' });
  }

  // Convert to numbers and validate
  var mphNum = parseFloat(mph);
  var rpmNum = parseFloat(rpm);
  
  if(mphNum < 10){
    mphNum += 70;
  } else if(mphNum < 20 && mphNum > 9){
    mphNum+=60;
  }
  
  if (isNaN(mphNum) || isNaN(rpmNum) || mphNum < 1 || mphNum > 120 || rpmNum < 1 || rpmNum > 5000) {
    return res.status(400).json({ error: 'Invalid MPH or RPM values' });
  }

  // If pitchType is provided, process as a full pitch record
  if (pitchType && pitchTypes[pitchType]) {
    const pitchName = pitchTypes[pitchType];
    
    // Update stats (same logic as /api/pitch endpoint)
    if (!pitchStats[pitchType]) {
      pitchStats[pitchType] = {
        name: pitchName,
        minMPH: mphNum,
        maxMPH: mphNum,
        minRPM: rpmNum,
        maxRPM: rpmNum,
        count: 0,
        pitches: []
      };
    }
    
    const stats = pitchStats[pitchType];
    stats.minMPH = Math.min(stats.minMPH, mphNum);
    stats.maxMPH = Math.max(stats.maxMPH, mphNum);
    stats.minRPM = Math.min(stats.minRPM, rpmNum);
    stats.maxRPM = Math.max(stats.maxRPM, rpmNum);
    stats.count++;
    const pitch = {
      number: stats.count, 
      mph: mphNum, 
      rpm: rpmNum,
      horzBreak: horzBreak || null,
      vertBreak: vertBreak || null
    };
    stats.pitches.push(pitch);

    const pitchData = {
      pitchType,
      pitchName,
      mph: mphNum,
      rpm: rpmNum,
      horzBreak: horzBreak || null,
      vertBreak: vertBreak || null,
      timestamp: new Date().toISOString(),
      source: 'ocr'
    };

    // Broadcast full pitch data to all WebSocket clients
    wss.clients.forEach(client => {
      if (client.readyState === WebSocket.OPEN) {
        client.send(JSON.stringify({
          type: 'pitch',
          data: pitchData,
          stats: pitchStats
        }));
      }
    });

    // Save to file
    try {
      fs.writeFileSync('pitch-stats.json', JSON.stringify(pitchStats, null, 2));
    } catch (err) {
      console.error('Error saving stats:', err);
    }

    console.log('OCR Pitch Data Processed:', pitchData);
    res.json({ success: true, data: pitchData, stats: pitchStats });
    
  } else {
    // If no pitchType provided, just send speed data (like /api/speed endpoint)
    const speedData = {
      mph: mphNum,
      rpm: rpmNum,
      horzBreak: horzBreak || null,
      vertBreak: vertBreak || null,
      timestamp: new Date().toISOString(),
      source: 'ocr'
    };

    // Broadcast speed data to all WebSocket clients
    wss.clients.forEach(client => {
      if (client.readyState === WebSocket.OPEN) {
        client.send(JSON.stringify({
          type: 'ocr_data',
          data: speedData
        }));
      }
    });
    res.json({ success: true, data: speedData });
  }
});

// Optional: Add a new endpoint specifically for OCR pitch classification
app.post('/api/ocr_pitch_complete', (req, res) => {
  const { mph, rpm, horzBreak, vertBreak, pitchType, confidence } = req.body;
  
  if (!mph || !rpm || !pitchType) {
    return res.status(400).json({ error: 'MPH, RPM, and pitchType are required' });
  }

  const mphNum = parseFloat(mph);
  const rpmNum = parseFloat(rpm);
  
  if (isNaN(mphNum) || isNaN(rpmNum)) {
    return res.status(400).json({ error: 'Invalid MPH or RPM values' });
  }

  if (!pitchTypes[pitchType]) {
    return res.status(400).json({ error: 'Invalid pitch type' });
  }

  const pitchName = pitchTypes[pitchType];
  
  // Update stats
  if (!pitchStats[pitchType]) {
    pitchStats[pitchType] = {
      name: pitchName,
      minMPH: mphNum,
      maxMPH: mphNum,
      minRPM: rpmNum,
      maxRPM: rpmNum,
      count: 0,
      pitches: []
    };
  }
  
  const stats = pitchStats[pitchType];
  stats.minMPH = Math.min(stats.minMPH, mphNum);
  stats.maxMPH = Math.max(stats.maxMPH, mphNum);
  stats.minRPM = Math.min(stats.minRPM, rpmNum);
  stats.maxRPM = Math.max(stats.maxRPM, rpmNum);
  stats.count++;
  
  const pitch = {
    number: stats.count, 
    mph: mphNum, 
    rpm: rpmNum,
    horzBreak: horzBreak || null,
    vertBreak: vertBreak || null,
    confidence: confidence || null,
    source: 'ocr_auto'
  };
  stats.pitches.push(pitch);

  const pitchData = {
    pitchType,
    pitchName,
    mph: mphNum,
    rpm: rpmNum,
    horzBreak: horzBreak || null,
    vertBreak: vertBreak || null,
    confidence: confidence || null,
    timestamp: new Date().toISOString(),
    source: 'ocr_auto'
  };

  // Broadcast to all WebSocket clients
  wss.clients.forEach(client => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(JSON.stringify({
        type: 'pitch',
        data: pitchData,
        stats: pitchStats
      }));
    }
  });

  // Save to file
  try {
    fs.writeFileSync('pitch-stats.json', JSON.stringify(pitchStats, null, 2));
  } catch (err) {
    console.error('Error saving stats:', err);
  }

  res.json({ success: true, data: pitchData, stats: pitchStats });
});

// Update pitches endpoint
app.post('/api/update-pitches', (req, res) => {
  const { pitchType, pitches } = req.body;
  
  if (!pitchType || !pitches || !Array.isArray(pitches)) {
    return res.status(400).json({ error: 'Invalid request data' });
  }
  
  if (!pitchStats[pitchType]) {
    return res.status(404).json({ error: 'Pitch type not found' });
  }
  
  // Update the pitches array
  pitchStats[pitchType].pitches = pitches;
  pitchStats[pitchType].count = pitches.length;
  
  // Recalculate min/max values
  if (pitches.length > 0) {
    const mphValues = pitches.map(p => p.mph);
    const rpmValues = pitches.map(p => p.rpm);
    
    pitchStats[pitchType].minMPH = Math.min(...mphValues);
    pitchStats[pitchType].maxMPH = Math.max(...mphValues);
    pitchStats[pitchType].minRPM = Math.min(...rpmValues);
    pitchStats[pitchType].maxRPM = Math.max(...rpmValues);
  } else {
    // If no pitches left, remove the pitch type
    delete pitchStats[pitchType];
  }
  
  // Save to file
  try {
    fs.writeFileSync('pitch-stats.json', JSON.stringify(pitchStats, null, 2));
  } catch (err) {
    console.error('Error saving stats:', err);
  }
  
  // Broadcast updated stats to all clients
  wss.clients.forEach(client => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(JSON.stringify({
        type: 'stats',
        stats: pitchStats
      }));
    }
  });
  
  res.json({ success: true, stats: pitchStats });
});

// Delete single pitch endpoint
app.post('/api/delete-pitch', (req, res) => {
  const { pitchType, pitchIndex } = req.body;
  
  if (!pitchType || pitchIndex === undefined) {
    return res.status(400).json({ error: 'Invalid request data' });
  }
  
  if (!pitchStats[pitchType] || !pitchStats[pitchType].pitches) {
    return res.status(404).json({ error: 'Pitch type not found' });
  }
  
  const pitches = pitchStats[pitchType].pitches;
  
  if (pitchIndex < 0 || pitchIndex >= pitches.length) {
    return res.status(400).json({ error: 'Invalid pitch index' });
  }
  
  // Remove the pitch
  pitches.splice(pitchIndex, 1);
  pitchStats[pitchType].count = pitches.length;
  
  // Renumber remaining pitches
  pitches.forEach((pitch, index) => {
    pitch.number = index + 1;
  });
  
  // Recalculate min/max values or remove pitch type if empty
  if (pitches.length > 0) {
    const mphValues = pitches.map(p => p.mph);
    const rpmValues = pitches.map(p => p.rpm);
    
    pitchStats[pitchType].minMPH = Math.min(...mphValues);
    pitchStats[pitchType].maxMPH = Math.max(...mphValues);
    pitchStats[pitchType].minRPM = Math.min(...rpmValues);
    pitchStats[pitchType].maxRPM = Math.max(...rpmValues);
  } else {
    delete pitchStats[pitchType];
  }
  
  // Save to file
  try {
    fs.writeFileSync('pitch-stats.json', JSON.stringify(pitchStats, null, 2));
  } catch (err) {
    console.error('Error saving stats:', err);
  }
  
  // Broadcast updated stats to all clients
  wss.clients.forEach(client => {
    if (client.readyState === WebSocket.OPEN) {
      client.send(JSON.stringify({
        type: 'stats',
        stats: pitchStats
      }));
    }
  });
  
  res.json({ success: true, stats: pitchStats });
});

// WebSocket connection handling
wss.on('connection', (ws) => {
  console.log('New WebSocket connection');
  
  // Send current stats to new client
  ws.send(JSON.stringify({
    type: 'stats',
    stats: pitchStats
  }));
  
  ws.on('close', () => {
    console.log('WebSocket connection closed');
  });
});

// Load existing stats on startup
try {
  if (fs.existsSync('pitch-stats.json')) {
    const savedStats = fs.readFileSync('pitch-stats.json', 'utf8');
    pitchStats = JSON.parse(savedStats);
    console.log('Loaded existing pitch stats');
  }
} catch (err) {
  console.error('Error loading stats:', err);
}

// Get all local IP addresses
function getAllLocalIPAddresses() {
  const interfaces = os.networkInterfaces();
  const addresses = [];
  
  for (const name of Object.keys(interfaces)) {
    for (const iface of interfaces[name]) {
      if (iface.family === 'IPv4' && !iface.internal) {
        addresses.push({
          interface: name,
          address: iface.address
        });
      }
    }
  }
  
  return addresses;
}

const PORT = process.env.PORT || 3000;
server.listen(PORT, '0.0.0.0', () => {
  const addresses = getAllLocalIPAddresses();
  
  console.log(`\n🎯 Baseball Pitch Tagging Server Running!`);
  console.log(`📍 Local Access: http://localhost:${PORT}`);
  
  if (addresses.length > 0) {
    console.log(`\n🌐 Network Access:`);
    addresses.forEach(addr => {
      console.log(`   ${addr.interface}: http://${addr.address}:${PORT}`);
    });
    
    console.log(`\n📱 Share these URLs with other devices on your network:`);
    addresses.forEach(addr => {
      console.log(`   Admin: http://${addr.address}:${PORT}/admin.html`);
      console.log(`   Broadcast: http://${addr.address}:${PORT}/broadcast.html`);
    });
  } else {
    console.log(`⚠️  No network interfaces found. Server only accessible locally.`);
  }
  
  console.log(`\n🔧 Make sure your firewall allows connections on port ${PORT}`);
});