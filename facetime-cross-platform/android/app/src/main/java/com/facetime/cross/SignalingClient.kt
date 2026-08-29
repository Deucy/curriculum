package com.facetime.cross

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * Thin WebSocket client for the signaling protocol implemented by
 * signaling-server/server.js. Room-based: the first client to join a room
 * becomes the "initiator" and creates the SDP offer once a second peer joins.
 */
class SignalingClient(
    private val serverUrl: String,
    private val room: String,
    private val listener: Listener
) {
    interface Listener {
        fun onJoined(isInitiator: Boolean)
        fun onPeerJoined()
        fun onPeerLeft()
        fun onRoomFull()
        fun onOffer(sdp: String)
        fun onAnswer(sdp: String)
        fun onIceCandidate(sdpMid: String?, sdpMLineIndex: Int, candidate: String)
        fun onSignalingError(message: String)
    }

    private val client = OkHttpClient.Builder()
        .readTimeout(0, TimeUnit.MILLISECONDS) // Keep the socket open indefinitely.
        .pingInterval(20, TimeUnit.SECONDS)
        .build()

    private var webSocket: WebSocket? = null

    fun connect() {
        val request = Request.Builder().url(serverUrl).build()
        webSocket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                send(JSONObject().put("type", "join").put("room", room))
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                handleMessage(text)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                listener.onSignalingError(t.message ?: "WebSocket failure")
            }
        })
    }

    fun disconnect() {
        webSocket?.close(1000, "bye")
        webSocket = null
    }

    fun sendOffer(sdp: String) {
        send(JSONObject().put("type", "offer").put("sdp", sdp))
    }

    fun sendAnswer(sdp: String) {
        send(JSONObject().put("type", "answer").put("sdp", sdp))
    }

    fun sendIceCandidate(sdpMid: String?, sdpMLineIndex: Int, candidate: String) {
        send(
            JSONObject()
                .put("type", "candidate")
                .put("sdpMid", sdpMid)
                .put("sdpMLineIndex", sdpMLineIndex)
                .put("candidate", candidate)
        )
    }

    private fun send(json: JSONObject) {
        webSocket?.send(json.toString())
    }

    private fun handleMessage(text: String) {
        val json = JSONObject(text)
        when (json.optString("type")) {
            "joined" -> listener.onJoined(json.optBoolean("initiator"))
            "peer-joined" -> listener.onPeerJoined()
            "peer-left" -> listener.onPeerLeft()
            "room-full" -> listener.onRoomFull()
            "offer" -> listener.onOffer(json.getString("sdp"))
            "answer" -> listener.onAnswer(json.getString("sdp"))
            "candidate" -> listener.onIceCandidate(
                json.optString("sdpMid").takeIf { json.has("sdpMid") && !json.isNull("sdpMid") },
                json.optInt("sdpMLineIndex"),
                json.getString("candidate")
            )
        }
    }
}
