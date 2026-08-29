import Foundation

/// Mirrors the JSON protocol implemented by signaling-server/server.js and by
/// the Android SignalingClient, so an iOS device can call an Android device
/// through the same relay.
protocol SignalingClientDelegate: AnyObject {
    func signalingClient(_ client: SignalingClient, didJoinAsInitiator isInitiator: Bool)
    func signalingClientPeerJoined(_ client: SignalingClient)
    func signalingClientPeerLeft(_ client: SignalingClient)
    func signalingClientRoomFull(_ client: SignalingClient)
    func signalingClient(_ client: SignalingClient, didReceiveOffer sdp: String)
    func signalingClient(_ client: SignalingClient, didReceiveAnswer sdp: String)
    func signalingClient(_ client: SignalingClient, didReceiveCandidate sdpMid: String?, sdpMLineIndex: Int32, candidate: String)
    func signalingClient(_ client: SignalingClient, didFailWithError error: Error)
}

final class SignalingClient: NSObject {
    weak var delegate: SignalingClientDelegate?

    private let serverURL: URL
    private let room: String
    private var task: URLSessionWebSocketTask?
    private lazy var session = URLSession(configuration: .default)

    init(serverURL: URL, room: String) {
        self.serverURL = serverURL
        self.room = room
    }

    func connect() {
        let task = session.webSocketTask(with: serverURL)
        self.task = task
        task.resume()
        listen()
        sendJSON(["type": "join", "room": room])
    }

    func disconnect() {
        task?.cancel(with: .goingAway, reason: nil)
        task = nil
    }

    func send(offer sdp: String) {
        sendJSON(["type": "offer", "sdp": sdp])
    }

    func send(answer sdp: String) {
        sendJSON(["type": "answer", "sdp": sdp])
    }

    func send(candidate: String, sdpMid: String?, sdpMLineIndex: Int32) {
        var payload: [String: Any] = [
            "type": "candidate",
            "candidate": candidate,
            "sdpMLineIndex": sdpMLineIndex
        ]
        payload["sdpMid"] = sdpMid
        sendJSON(payload)
    }

    private func sendJSON(_ dict: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: dict),
              let text = String(data: data, encoding: .utf8) else { return }
        task?.send(.string(text)) { [weak self] error in
            guard let self, let error else { return }
            self.delegate?.signalingClient(self, didFailWithError: error)
        }
    }

    private func listen() {
        task?.receive { [weak self] result in
            guard let self else { return }
            switch result {
            case .failure(let error):
                self.delegate?.signalingClient(self, didFailWithError: error)
            case .success(let message):
                if case .string(let text) = message {
                    self.handle(text)
                }
                self.listen() // Keep listening for the next frame.
            }
        }
    }

    private func handle(_ text: String) {
        guard let data = text.data(using: .utf8),
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = json["type"] as? String else { return }

        switch type {
        case "joined":
            delegate?.signalingClient(self, didJoinAsInitiator: json["initiator"] as? Bool ?? false)
        case "peer-joined":
            delegate?.signalingClientPeerJoined(self)
        case "peer-left":
            delegate?.signalingClientPeerLeft(self)
        case "room-full":
            delegate?.signalingClientRoomFull(self)
        case "offer":
            if let sdp = json["sdp"] as? String {
                delegate?.signalingClient(self, didReceiveOffer: sdp)
            }
        case "answer":
            if let sdp = json["sdp"] as? String {
                delegate?.signalingClient(self, didReceiveAnswer: sdp)
            }
        case "candidate":
            if let candidate = json["candidate"] as? String {
                let sdpMid = json["sdpMid"] as? String
                let sdpMLineIndex = Int32(json["sdpMLineIndex"] as? Int ?? 0)
                delegate?.signalingClient(self, didReceiveCandidate: sdpMid, sdpMLineIndex: sdpMLineIndex, candidate: candidate)
            }
        default:
            break
        }
    }
}
