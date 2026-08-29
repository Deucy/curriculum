// Minimal WebRTC signaling relay.
//
// It never inspects or understands SDP/ICE payloads; it only pairs two
// clients into a "room" and relays whatever offer/answer/candidate messages
// they send to each other. Actual audio/video media never touches this
// server - it flows peer-to-peer (or through a TURN relay) once WebRTC
// negotiation finishes. Because both the Android and iOS clients speak this
// same JSON protocol, a phone on Android can call a phone on iOS (or a
// browser, or anything else implementing the same protocol).
//
// Message shapes:
//   Client -> Server: { type: "join", room: string }
//   Server -> Client: { type: "joined", initiator: boolean }
//   Server -> Client: { type: "peer-joined" }
//   Server -> Client: { type: "peer-left" }
//   Server -> Client: { type: "room-full" }
//   Client <-> Server (relayed as-is to the other peer in the room):
//     { type: "offer", sdp: string }
//     { type: "answer", sdp: string }
//     { type: "candidate", candidate: string, sdpMid: string|null, sdpMLineIndex: number }

const http = require('http');
const WebSocket = require('ws');

const PORT = process.env.PORT || 8080;
const MAX_PEERS_PER_ROOM = 2;
const RELAYED_TYPES = new Set(['offer', 'answer', 'candidate']);

const server = http.createServer((req, res) => {
  res.writeHead(200, { 'Content-Type': 'text/plain' });
  res.end('FaceTime cross-platform signaling server is running.\n');
});

const wss = new WebSocket.Server({ server });

/** @type {Map<string, Set<WebSocket>>} */
const rooms = new Map();

function send(ws, message) {
  if (ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(message));
  }
}

function broadcastToOthers(room, sender, message) {
  const peers = rooms.get(room);
  if (!peers) return;
  for (const peer of peers) {
    if (peer !== sender) {
      send(peer, message);
    }
  }
}

function leaveRoom(ws) {
  const room = ws.room;
  if (!room) return;

  const peers = rooms.get(room);
  if (!peers) return;

  peers.delete(ws);
  ws.room = null;

  if (peers.size === 0) {
    rooms.delete(room);
  } else {
    broadcastToOthers(room, ws, { type: 'peer-left' });
  }
}

wss.on('connection', (ws) => {
  ws.room = null;
  ws.isAlive = true;

  ws.on('pong', () => {
    ws.isAlive = true;
  });

  ws.on('message', (raw) => {
    let message;
    try {
      message = JSON.parse(raw.toString());
    } catch (err) {
      return; // Ignore malformed frames.
    }

    if (message.type === 'join') {
      const room = String(message.room || '').trim();
      if (!room) return;
      if (ws.room) leaveRoom(ws); // Re-joining: drop the previous room first.

      let peers = rooms.get(room);
      if (!peers) {
        peers = new Set();
        rooms.set(room, peers);
      }

      if (peers.size >= MAX_PEERS_PER_ROOM) {
        send(ws, { type: 'room-full' });
        return;
      }

      const isInitiator = peers.size === 0;
      peers.add(ws);
      ws.room = room;

      send(ws, { type: 'joined', initiator: isInitiator });
      broadcastToOthers(room, ws, { type: 'peer-joined' });
      return;
    }

    if (RELAYED_TYPES.has(message.type)) {
      if (!ws.room) return;
      broadcastToOthers(ws.room, ws, message);
    }
  });

  ws.on('close', () => leaveRoom(ws));
  ws.on('error', () => leaveRoom(ws));
});

// Drop dead connections (e.g. phones that lost network without a clean close).
const heartbeat = setInterval(() => {
  for (const ws of wss.clients) {
    if (ws.isAlive === false) {
      ws.terminate();
      continue;
    }
    ws.isAlive = false;
    ws.ping();
  }
}, 30000);

wss.on('close', () => clearInterval(heartbeat));

server.listen(PORT, () => {
  console.log(`Signaling server listening on port ${PORT}`);
});
