package com.facetime.cross

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import org.webrtc.EglBase
import org.webrtc.IceCandidate
import org.webrtc.PeerConnection
import org.webrtc.SessionDescription
import org.webrtc.SurfaceViewRenderer
import org.webrtc.VideoTrack

class MainActivity : AppCompatActivity(), SignalingClient.Listener, WebRtcClient.Listener {

    private lateinit var localRenderer: SurfaceViewRenderer
    private lateinit var remoteRenderer: SurfaceViewRenderer
    private lateinit var serverUrlInput: EditText
    private lateinit var roomInput: EditText
    private lateinit var joinButton: Button

    private val eglBase: EglBase = EglBase.create()
    private lateinit var webRtcClient: WebRtcClient
    private var signalingClient: SignalingClient? = null
    private var isInitiator = false
    private var isJoined = false

    private val permissionRequest = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        if (grants.values.all { it }) {
            initWebRtc()
        } else {
            Toast.makeText(this, "Camera and microphone permissions are required", Toast.LENGTH_LONG).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        localRenderer = findViewById(R.id.local_renderer)
        remoteRenderer = findViewById(R.id.remote_renderer)
        serverUrlInput = findViewById(R.id.server_url_input)
        roomInput = findViewById(R.id.room_input)
        joinButton = findViewById(R.id.join_button)

        localRenderer.init(eglBase.eglBaseContext, null)
        remoteRenderer.init(eglBase.eglBaseContext, null)
        localRenderer.setMirror(true)
        localRenderer.setZOrderMediaOverlay(true)

        joinButton.setOnClickListener { onJoinOrLeaveClicked() }

        requestPermissionsIfNeeded()
    }

    private fun requestPermissionsIfNeeded() {
        val needed = listOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO).filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (needed.isEmpty()) initWebRtc() else permissionRequest.launch(needed.toTypedArray())
    }

    private fun initWebRtc() {
        webRtcClient = WebRtcClient(this, eglBase.eglBaseContext, this)
        webRtcClient.startLocalMedia()
        webRtcClient.localVideoTrack?.addSink(localRenderer)
    }

    private fun onJoinOrLeaveClicked() {
        if (isJoined) {
            leaveCall()
            return
        }

        val serverUrl = serverUrlInput.text.toString().trim()
        val room = roomInput.text.toString().trim()
        if (serverUrl.isEmpty() || room.isEmpty()) {
            Toast.makeText(this, "Enter a server URL and room ID", Toast.LENGTH_SHORT).show()
            return
        }

        isJoined = true
        joinButton.text = "Leave"
        signalingClient = SignalingClient(serverUrl, room, this)
        signalingClient?.connect()
    }

    private fun leaveCall() {
        isJoined = false
        joinButton.text = "Join Call"
        signalingClient?.disconnect()
        signalingClient = null
        webRtcClient.close()
        remoteRenderer.clearImage()
        initWebRtc() // Re-prepare local media/tracks for the next call.
    }

    // --- SignalingClient.Listener ---

    override fun onJoined(isInitiator: Boolean) {
        this.isInitiator = isInitiator
        runOnUiThread { webRtcClient.createPeerConnection() }
    }

    override fun onPeerJoined() {
        runOnUiThread {
            if (isInitiator) {
                webRtcClient.createOffer { description ->
                    signalingClient?.sendOffer(description.description)
                }
            }
        }
    }

    override fun onPeerLeft() {
        runOnUiThread { remoteRenderer.clearImage() }
    }

    override fun onRoomFull() {
        runOnUiThread {
            Toast.makeText(this, "Room is full (max 2 participants)", Toast.LENGTH_LONG).show()
            leaveCall()
        }
    }

    override fun onOffer(sdp: String) {
        runOnUiThread {
            webRtcClient.setRemoteDescription(SessionDescription(SessionDescription.Type.OFFER, sdp))
            webRtcClient.createAnswer { description ->
                signalingClient?.sendAnswer(description.description)
            }
        }
    }

    override fun onAnswer(sdp: String) {
        runOnUiThread {
            webRtcClient.setRemoteDescription(SessionDescription(SessionDescription.Type.ANSWER, sdp))
        }
    }

    override fun onIceCandidate(sdpMid: String?, sdpMLineIndex: Int, candidate: String) {
        runOnUiThread {
            webRtcClient.addIceCandidate(IceCandidate(sdpMid, sdpMLineIndex, candidate))
        }
    }

    override fun onSignalingError(message: String) {
        runOnUiThread {
            Toast.makeText(this, "Signaling error: $message", Toast.LENGTH_LONG).show()
        }
    }

    // --- WebRtcClient.Listener ---

    override fun onLocalIceCandidate(candidate: IceCandidate) {
        signalingClient?.sendIceCandidate(candidate.sdpMid, candidate.sdpMLineIndex, candidate.sdp)
    }

    override fun onRemoteVideoTrack(track: VideoTrack) {
        runOnUiThread { track.addSink(remoteRenderer) }
    }

    override fun onIceConnectionStateChanged(state: PeerConnection.IceConnectionState) {
        // Hook point for surfacing connection state (connecting/connected/disconnected) in the UI.
    }

    override fun onDestroy() {
        super.onDestroy()
        signalingClient?.disconnect()
        if (::webRtcClient.isInitialized) webRtcClient.close()
        localRenderer.release()
        remoteRenderer.release()
        eglBase.release()
    }
}
