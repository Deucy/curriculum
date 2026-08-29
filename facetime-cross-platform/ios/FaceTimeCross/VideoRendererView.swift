import SwiftUI
import WebRTC

/// Bridges an RTCVideoTrack to a Metal-backed RTCMTLVideoView inside SwiftUI.
struct VideoRendererView: UIViewRepresentable {
    let videoTrack: RTCVideoTrack?

    func makeUIView(context: Context) -> RTCMTLVideoView {
        let view = RTCMTLVideoView()
        view.videoContentMode = .scaleAspectFill
        return view
    }

    func updateUIView(_ uiView: RTCMTLVideoView, context: Context) {
        context.coordinator.attach(videoTrack, to: uiView)
    }

    func makeCoordinator() -> Coordinator {
        Coordinator()
    }

    final class Coordinator {
        private weak var currentTrack: RTCVideoTrack?

        func attach(_ track: RTCVideoTrack?, to view: RTCMTLVideoView) {
            guard currentTrack !== track else { return }
            currentTrack?.remove(view)
            currentTrack = track
            track?.add(view)
        }
    }
}
