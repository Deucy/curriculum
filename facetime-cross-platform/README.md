# FaceTime Cross

A minimal, cross-platform 1:1 video calling app: a native **Android** client
(Kotlin) and a native **iOS** client (Swift) that can call each other — or
any other client implementing the same protocol — over standard **WebRTC**.
"Compatible with other operating systems" here means the two apps don't
speak a proprietary protocol to each other: they use WebRTC's standard
SDP/ICE negotiation over a thin JSON signaling layer, so an Android phone
can place a video call to an iPhone (or a Mac, or a browser tab running the
same protocol) directly.

## Architecture

```
 Android app  <---- WebSocket (JSON) ---->  Node.js signaling server  <---- WebSocket (JSON) ---->  iOS app
      |                                                                                                |
      +------------------------------ WebRTC media (audio/video), peer-to-peer or via TURN ------------+
```

- **`signaling-server/`** — A small Node.js/`ws` WebSocket relay. It pairs
  two clients into a "room" and forwards SDP offers/answers and ICE
  candidates between them. It never touches audio/video media itself, and
  it doesn't care what platform either client is — it only relays JSON.
- **`android/`** — Native Android app (Kotlin) using the
  [`stream-webrtc-android`](https://github.com/GetStream/webrtc-android)
  library (a maintained drop-in build of Google's WebRTC for Android — the
  original `org.webrtc:google-webrtc` artifact was only ever published to
  JCenter, which shut down in 2022) and OkHttp for the WebSocket signaling
  connection.
- **`ios/`** — Native iOS app (Swift/SwiftUI) using the
  [`GoogleWebRTC`](https://cocoapods.org/pods/GoogleWebRTC) CocoaPod and
  `URLSessionWebSocketTask` for signaling.

Both clients implement the exact same signaling protocol (see
`signaling-server/server.js` for the message shapes), and both use standard
WebRTC (SDP + ICE + DTLS-SRTP) for the actual call — that's what makes them
interoperable rather than two apps that merely look similar.

## Call flow

1. Both apps connect to the signaling server's WebSocket and send
   `{"type": "join", "room": "<room-id>"}`.
2. The first client into a room is told it's the `initiator`; the second
   triggers a `peer-joined` event sent to the first.
3. The initiator creates a WebRTC offer and sends it through the signaling
   server; the other side creates an answer and sends it back.
4. Both sides exchange ICE candidates as they're discovered.
5. Once negotiation completes, audio/video flows **directly between the two
   devices** (or through a TURN relay if a direct path isn't reachable) —
   not through the signaling server.

## Running it

### 1. Signaling server

```sh
cd signaling-server
npm install
npm start   # listens on :8080 by default (set PORT to change it)
```

For real devices (not emulators/simulators on the same machine as the
server), deploy this somewhere reachable and put it behind TLS so you can
use `wss://` — see "Production notes" below.

### 2. Android client

Open `android/` in Android Studio (Hedgehog or newer), let Gradle sync, and
run on a device or emulator. The default server URL field is
`ws://10.0.2.2:8080`, which is the Android emulator's alias for your host
machine's `localhost` — change it to your server's address for a real
device.

### 3. iOS client

There's no checked-in `.xcodeproj` (not practical to hand-author as text).
Follow `ios/README.md` to create the Xcode project, drop in the provided
Swift sources, `pod install`, and run on a physical device (the simulator
has no camera).

### Making a call

1. Start the signaling server.
2. Launch the app on both devices, enter the **same server URL and room
   ID**, and tap **Join Call** on each.
3. The first device to join becomes the initiator; once the second joins,
   the call connects automatically.

## Production notes / next steps

This is a working MVP, not a production-hardened app. Before shipping:

- **TURN server**: The apps only configure a public STUN server
  (`stun.l.google.com:19302`), which is enough to test on the same Wi-Fi or
  many home networks, but calls across symmetric NATs / carrier NAT (common
  on cellular) will fail without a **TURN** relay (e.g.
  [coturn](https://github.com/coturn/coturn)). Add TURN server credentials
  to the `iceServers` list in `WebRtcClient.kt` and `WebRTCClient.swift`.
- **TLS**: Use `wss://` in production and drop
  `android:usesCleartextTraffic="true"` from the Android manifest — it's
  only there so the emulator can talk to a local `ws://` server during
  development.
- **Auth**: The signaling server accepts any room ID from anyone; add
  authentication/authorization before exposing it publicly.
- **Call signaling (ringing)**: There's no push-notification-based
  "incoming call" flow — both users currently have to be in the app and
  join the same room manually. Real ringing needs platform push (FCM /
  APNs VoIP push) to wake the app and prompt the callee.
- **Group calls**: The signaling server caps rooms at 2 peers by design
  (`MAX_PEERS_PER_ROOM`). Group calling needs either a mesh of peer
  connections per participant or an SFU (e.g.
  [LiveKit](https://livekit.io/), [mediasoup](https://mediasoup.org/)).
