package com.dubplayer.ai

import android.content.Context
import android.media.AudioAttributes
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.view.View
import android.widget.FrameLayout
import androidx.media3.common.AudioAttributes as Media3AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.StandardMessageCodec
import io.flutter.plugin.platform.PlatformView
import io.flutter.plugin.platform.PlatformViewFactory

class Media3VideoPlatformViewFactory(
    private val messenger: BinaryMessenger
) : PlatformViewFactory(StandardMessageCodec.INSTANCE) {
    override fun create(context: Context, viewId: Int, args: Any?): PlatformView {
        @Suppress("UNCHECKED_CAST")
        val params = args as? Map<String, Any?>
        return Media3VideoPlatformView(context, viewId, messenger, params)
    }
}

class Media3VideoPlatformView(
    private val context: Context,
    viewId: Int,
    messenger: BinaryMessenger,
    params: Map<String, Any?>?
) : PlatformView, MethodChannel.MethodCallHandler, EventChannel.StreamHandler {

    private val container = FrameLayout(context)
    private val playerView = PlayerView(context).apply {
        useController = false // Custom MX Player-style Flutter overlay
        resizeMode = AspectRatioFrameLayout.RESIZE_MODE_FIT
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
    }

    private val exoPlayer: ExoPlayer = ExoPlayer.Builder(context)
        .setAudioAttributes(
            Media3AudioAttributes.Builder()
                .setUsage(C.USAGE_MEDIA)
                .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE)
                .build(),
            true
        )
        .build()

    private val dubCoordinator = AudioSyncCoordinator(context, exoPlayer)

    private val methodChannel = MethodChannel(messenger, "com.dubplayer.ai/media3_player_$viewId")
    private val eventChannel = EventChannel(messenger, "com.dubplayer.ai/media3_events_$viewId")
    private var eventSink: EventChannel.EventSink? = null
    private val mainHandler = Handler(Looper.getMainLooper())

    private val ticker = object : Runnable {
        override fun run() {
            if (exoPlayer.isPlaying || exoPlayer.duration > 0) {
                emitEvent(
                    mapOf(
                        "type" to "position",
                        "positionMs" to exoPlayer.currentPosition,
                        "durationMs" to exoPlayer.duration.coerceAtLeast(0L),
                        "bufferedMs" to exoPlayer.bufferedPosition,
                        "isPlaying" to exoPlayer.isPlaying,
                        "audioMode" to dubCoordinator.currentMode
                    )
                )
                dubCoordinator.syncTick(exoPlayer.currentPosition)
            }
            mainHandler.postDelayed(this, 200L)
        }
    }

    init {
        playerView.player = exoPlayer
        container.addView(playerView)
        methodChannel.setMethodCallHandler(this)
        eventChannel.setStreamHandler(this)

        exoPlayer.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(playbackState: Int) {
                val stateName = when (playbackState) {
                    Player.STATE_IDLE -> "idle"
                    Player.STATE_BUFFERING -> "buffering"
                    Player.STATE_READY -> "ready"
                    Player.STATE_ENDED -> "ended"
                    else -> "unknown"
                }
                emitEvent(
                    mapOf(
                        "type" to "state",
                        "state" to stateName,
                        "durationMs" to exoPlayer.duration.coerceAtLeast(0L)
                    )
                )
            }

            override fun onIsPlayingChanged(isPlaying: Boolean) {
                dubCoordinator.onPlayStateChanged(isPlaying, exoPlayer.currentPosition)
                emitEvent(mapOf("type" to "playing", "isPlaying" to isPlaying))
            }

            override fun onPlayerError(error: PlaybackException) {
                emitEvent(mapOf("type" to "error", "message" to (error.message ?: "Playback error")))
            }
        })

        val initialUri = params?.get("uri") as? String
        if (!initialUri.isNullOrBlank()) {
            loadSource(initialUri, params["autoPlay"] as? Boolean ?: false)
        }
        mainHandler.post(ticker)
    }

    private fun loadSource(uriString: String, autoPlay: Boolean) {
        dubCoordinator.clearChunks()
        val uri = if (uriString.startsWith("http") || uriString.startsWith("content://") || uriString.startsWith("file://")) {
            Uri.parse(uriString)
        } else {
            Uri.parse("file://$uriString")
        }
        val item = MediaItem.fromUri(uri)
        exoPlayer.setMediaItem(item)
        exoPlayer.prepare()
        exoPlayer.playWhenReady = autoPlay
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "load" -> {
                val uri = call.argument<String>("uri") ?: return result.error("ARG", "Missing uri", null)
                val autoPlay = call.argument<Boolean>("autoPlay") ?: true
                loadSource(uri, autoPlay)
                result.success(null)
            }
            "play" -> {
                exoPlayer.play()
                result.success(null)
            }
            "pause" -> {
                exoPlayer.pause()
                result.success(null)
            }
            "seekTo" -> {
                val posMs = (call.argument<Number>("positionMs")?.toLong() ?: 0L).coerceAtLeast(0L)
                dubCoordinator.onSeek(posMs)
                exoPlayer.seekTo(posMs)
                result.success(null)
            }
            "setSpeed" -> {
                val speed = (call.argument<Number>("speed")?.toFloat() ?: 1.0f).coerceIn(0.5f, 2.5f)
                exoPlayer.playbackParameters = PlaybackParameters(speed)
                result.success(null)
            }
            "setResizeMode" -> {
                val mode = when (call.argument<String>("mode") ?: "fit") {
                    "fill" -> AspectRatioFrameLayout.RESIZE_MODE_FILL
                    "crop" -> AspectRatioFrameLayout.RESIZE_MODE_ZOOM
                    "fixed_width" -> AspectRatioFrameLayout.RESIZE_MODE_FIXED_WIDTH
                    else -> AspectRatioFrameLayout.RESIZE_MODE_FIT
                }
                playerView.resizeMode = mode
                result.success(null)
            }
            "setAudioMode" -> {
                val mode = call.argument<String>("mode") ?: "original"
                dubCoordinator.setMode(mode, exoPlayer.currentPosition)
                result.success(mode)
            }
            "pushDubChunk" -> {
                val index = call.argument<Int>("chunkIndex") ?: 0
                val startMs = (call.argument<Number>("startMs")?.toLong() ?: 0L)
                val endMs = (call.argument<Number>("endMs")?.toLong() ?: 0L)
                val b64 = call.argument<String>("audioBase64") ?: ""
                if (b64.isNotEmpty()) {
                    val bytes = Base64.decode(b64, Base64.DEFAULT)
                    dubCoordinator.addChunk(index, startMs, endMs, bytes)
                }
                result.success(null)
            }
            "clearDubChunks" -> {
                dubCoordinator.clearChunks()
                result.success(null)
            }
            else -> result.notImplemented()
        }
    }

    private fun emitEvent(payload: Map<String, Any?>) {
        mainHandler.post { eventSink?.success(payload) }
    }

    override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
        eventSink = events
    }

    override fun onCancel(arguments: Any?) {
        eventSink = null
    }

    override fun getView(): View = container

    override fun dispose() {
        mainHandler.removeCallbacks(ticker)
        dubCoordinator.release()
        methodChannel.setMethodCallHandler(null)
        eventChannel.setStreamHandler(null)
        exoPlayer.release()
    }
}
