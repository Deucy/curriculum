import SwiftUI

struct ContentView: View {
    @StateObject private var callManager = CallManager()
    @State private var serverURLText = "wss://your-signaling-server.example.com"
    @State private var roomText = "demo-room"

    var body: some View {
        VStack(spacing: 0) {
            ZStack(alignment: .bottomTrailing) {
                VideoRendererView(videoTrack: callManager.remoteVideoTrack)
                    .background(Color.black)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)

                VideoRendererView(videoTrack: callManager.localVideoTrack)
                    .frame(width: 120, height: 160)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                    .background(Color.black)
                    .padding(12)
            }

            VStack(spacing: 8) {
                if !callManager.statusMessage.isEmpty {
                    Text(callManager.statusMessage)
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }

                TextField("Signaling server URL", text: $serverURLText)
                    .textFieldStyle(.roundedBorder)
                    .autocapitalization(.none)
                    .disableAutocorrection(true)
                TextField("Room ID", text: $roomText)
                    .textFieldStyle(.roundedBorder)
                    .autocapitalization(.none)
                    .disableAutocorrection(true)

                Button(callManager.isConnected ? "Leave" : "Join Call") {
                    if callManager.isConnected {
                        callManager.leave()
                    } else if let url = URL(string: serverURLText) {
                        callManager.join(serverURL: url, room: roomText)
                    }
                }
                .buttonStyle(.borderedProminent)
                .frame(maxWidth: .infinity)
            }
            .padding()
        }
        .onAppear { callManager.requestPermissionsAndStartLocalMedia() }
    }
}
