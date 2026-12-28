package com.dubplayer.ai

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import androidx.media3.exoplayer.ExoPlayer
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.ConcurrentHashMap

/**
 * Coordinates instant (0ms) switching between ExoPlayer's original audio track
 * and synchronized live AI-dubbed audio chunks produced by the FastAPI WebSocket backend.
 */
class AudioSyncCoordinator(
    private val context: Context,
    private val exoPlayer: ExoPlayer
) {
    data class DubChunk(
        val index: Int,
        val startMs: Long,
        val endMs: Long,
        val file: File
    )

    private val chunks = ConcurrentHashMap<Int, DubChunk>()
    private val cacheDir: File = File(context.cacheDir, "dub_chunks").apply { mkdirs() }
    private var activePlayer: MediaPlayer? = null
    private var activeChunkIndex: Int = -1

    @Volatile
    var currentMode: String = "original"
        private set

    fun setMode(mode: String, currentPosMs: Long) {
        currentMode = if (mode == "dubbed") "dubbed" else "original"
        val isDub = currentMode == "dubbed"
        // Instant 0ms mute/unmute crossfade on ExoPlayer original track
        exoPlayer.volume = if (isDub) 0f else 1f
        if (!isDub) {
            stopActiveDubPlayer()
        } else if (exoPlayer.isPlaying) {
            syncTick(currentPosMs)
        }
    }

    fun addChunk(index: Int, startMs: Long, endMs: Long, mp3Bytes: ByteArray) {
        val outFile = File(cacheDir, "chunk_${index}_${startMs}.mp3")
        FileOutputStream(outFile).use { it.write(mp3Bytes) }
        chunks[index]?.file?.delete()
        chunks[index] = DubChunk(index, startMs, endMs, outFile)

        // Trim old chunks far behind playback to keep cache light
        if (chunks.size > 80) {
            val oldest = chunks.keys.minOrNull()
            if (oldest != null && oldest != activeChunkIndex) {
                chunks.remove(oldest)?.file?.delete()
            }
        }
    }

    fun syncTick(videoPosMs: Long) {
        if (currentMode != "dubbed" || !exoPlayer.isPlaying) return

        val target = chunks.values.firstOrNull { videoPosMs in it.startMs..it.endMs } ?: return
        if (activeChunkIndex == target.index && activePlayer?.isPlaying == true) {
            // Check gentle drift (>220ms) and re-sync if needed
            val expectedOffset = (videoPosMs - target.startMs).coerceAtLeast(0L).toInt()
            val actualPos = activePlayer?.currentPosition ?: expectedOffset
            if (kotlin.math.abs(actualPos - expectedOffset) > 220) {
                try { activePlayer?.seekTo(expectedOffset) } catch (_: Exception) {}
            }
            return
        }

        startChunk(target, (videoPosMs - target.startMs).coerceAtLeast(0L).toInt())
    }

    private fun startChunk(chunk: DubChunk, offsetMs: Int) {
        stopActiveDubPlayer()
        try {
            val mp = MediaPlayer().apply {
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                setDataSource(chunk.file.absolutePath)
                prepare()
                if (offsetMs > 40 && offsetMs < duration) {
                    seekTo(offsetMs)
                }
                start()
            }
            activePlayer = mp
            activeChunkIndex = chunk.index
        } catch (_: Exception) {
            activeChunkIndex = -1
        }
    }

    fun onPlayStateChanged(isPlaying: Boolean, currentPosMs: Long) {
        if (!isPlaying) {
            try { activePlayer?.pause() } catch (_: Exception) {}
        } else if (currentMode == "dubbed") {
            syncTick(currentPosMs)
        }
    }

    fun onSeek(newPosMs: Long) {
        stopActiveDubPlayer()
        if (currentMode == "dubbed" && exoPlayer.isPlaying) {
            syncTick(newPosMs)
        }
    }

    private fun stopActiveDubPlayer() {
        activePlayer?.let { mp ->
            try {
                if (mp.isPlaying) mp.stop()
                mp.release()
            } catch (_: Exception) {}
        }
        activePlayer = null
        activeChunkIndex = -1
    }

    fun clearChunks() {
        stopActiveDubPlayer()
        chunks.values.forEach { it.file.delete() }
        chunks.clear()
    }

    fun release() {
        clearChunks()
    }
}
