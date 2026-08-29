import AVFoundation
import Foundation
import WebRTC

/// Owns a WebRTCClient + SignalingClient pair for one call and exposes state
/// as @Published properties for the SwiftUI view layer.
final class CallManager: NSObject, ObservableObject {
    @Published var localVideoTrack: RTCVideoTrack?
    @Published var remoteVideoTrack: RTCVideoTrack?
    @Published var isConnected = false
    @Published var statusMessage = ""

    private let webRTCClient = WebRTCClient()
    private var signalingClient: SignalingClient?
    private var isInitiator = false

    override init() {
        super.init()
        webRTCClient.delegate = self
    }

    func requestPermissionsAndStartLocalMedia() {
        AVCaptureDevice.requestAccess(for: .video) { [weak self] videoGranted in
            AVCaptureDevice.requestAccess(for: .audio) { audioGranted in
                DispatchQueue.main.async {
                    guard videoGranted, audioGranted else {
                        self?.statusMessage = "Camera and microphone permissions are required"
                        return
                    }
                    self?.startLocalMedia()
                }
            }
        }
    }

    private func startLocalMedia() {
        webRTCClient.startLocalMedia()
        localVideoTrack = webRTCClient.localVideoTrack
    }

    func join(serverURL: URL, room: String) {
        let client = SignalingClient(serverURL: serverURL, room: room)
        client.delegate = self
        signalingClient = client
        client.connect()
        isConnected = true
        statusMessage = "Connecting..."
    }

    func leave() {
        signalingClient?.disconnect()
        signalingClient = nil
        webRTCClient.close()
        isConnected = false
        remoteVideoTrack = nil
        statusMessage = ""
        startLocalMedia() // Re-prepare local tracks for the next call.
    }
}

extension CallManager: SignalingClientDelegate {
    func signalingClient(_ client: SignalingClient, didJoinAsInitiator isInitiator: Bool) {
        self.isInitiator = isInitiator
        webRTCClient.createPeerConnection()
        statusMessage = "Waiting for the other side to join..."
    }

    func signalingClientPeerJoined(_ client: SignalingClient) {
        statusMessage = "Connecting call..."
        guard isInitiator else { return }
        webRTCClient.createOffer { [weak self] sdp in
            self?.signalingClient?.send(offer: sdp.sdp)
        }
    }

    func signalingClientPeerLeft(_ client: SignalingClient) {
        remoteVideoTrack = nil
        statusMessage = "The other participant left"
    }

    func signalingClientRoomFull(_ client: SignalingClient) {
        statusMessage = "Room is full (max 2 participants)"
        leave()
    }

    func signalingClient(_ client: SignalingClient, didReceiveOffer sdp: String) {
        webRTCClient.setRemoteDescription(RTCSessionDescription(type: .offer, sdp: sdp))
        webRTCClient.createAnswer { [weak self] answer in
            self?.signalingClient?.send(answer: answer.sdp)
        }
    }

    func signalingClient(_ client: SignalingClient, didReceiveAnswer sdp: String) {
        webRTCClient.setRemoteDescription(RTCSessionDescription(type: .answer, sdp: sdp))
    }

    func signalingClient(_ client: SignalingClient, didReceiveCandidate sdpMid: String?, sdpMLineIndex: Int32, candidate: String) {
        webRTCClient.addIceCandidate(RTCIceCandidate(sdp: candidate, sdpMLineIndex: sdpMLineIndex, sdpMid: sdpMid))
    }

    func signalingClient(_ client: SignalingClient, didFailWithError error: Error) {
        statusMessage = "Signaling error: \(error.localizedDescription)"
    }
}

extension CallManager: WebRTCClientDelegate {
    func webRTCClient(_ client: WebRTCClient, didGenerate candidate: RTCIceCandidate) {
        signalingClient?.send(candidate: candidate.sdp, sdpMid: candidate.sdpMid, sdpMLineIndex: candidate.sdpMLineIndex)
    }

    func webRTCClient(_ client: WebRTCClient, didReceiveRemoteVideoTrack track: RTCVideoTrack) {
        DispatchQueue.main.async {
            self.remoteVideoTrack = track
        }
    }

    func webRTCClient(_ client: WebRTCClient, didChangeConnectionState state: RTCIceConnectionState) {
        DispatchQueue.main.async {
            switch state {
            case .connected, .completed: self.statusMessage = "Connected"
            case .disconnected: self.statusMessage = "Disconnected"
            case .failed: self.statusMessage = "Connection failed"
            default: break
            }
        }
    }
}
