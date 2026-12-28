import 'dart:async';
import 'package:flutter/services.dart';

class Media3PlaybackEvent {
  final String type;
  final int positionMs;
  final int durationMs;
  final bool isPlaying;
  final String state;
  final String audioMode;
  final String? message;

  Media3PlaybackEvent({
    required this.type,
    this.positionMs = 0,
    this.durationMs = 0,
    this.isPlaying = false,
    this.state = '',
    this.audioMode = 'original',
    this.message,
  });

  factory Media3PlaybackEvent.fromMap(Map<dynamic, dynamic> m) =>
      Media3PlaybackEvent(
        type: m['type']?.toString() ?? '',
        positionMs: (m['positionMs'] as num?)?.toInt() ?? 0,
        durationMs: (m['durationMs'] as num?)?.toInt() ?? 0,
        isPlaying: m['isPlaying'] == true,
        state: m['state']?.toString() ?? '',
        audioMode: m['audioMode']?.toString() ?? 'original',
        message: m['message']?.toString(),
      );
}

class Media3PlayerController {
  final int viewId;
  late final MethodChannel _methods;
  late final EventChannel _events;
  StreamSubscription? _sub;
  final _eventController = StreamController<Media3PlaybackEvent>.broadcast();

  Stream<Media3PlaybackEvent> get events => _eventController.stream;

  Media3PlayerController(this.viewId) {
    _methods = MethodChannel('com.dubplayer.ai/media3_player_$viewId');
    _events = EventChannel('com.dubplayer.ai/media3_events_$viewId');
    _sub = _events.receiveBroadcastStream().listen((event) {
      if (event is Map) {
        _eventController.add(Media3PlaybackEvent.fromMap(event));
      }
    });
  }

  Future<void> load(String uri, {bool autoPlay = true}) =>
      _methods.invokeMethod('load', {'uri': uri, 'autoPlay': autoPlay});

  Future<void> play() => _methods.invokeMethod('play');
  Future<void> pause() => _methods.invokeMethod('pause');

  Future<void> seekTo(Duration pos) =>
      _methods.invokeMethod('seekTo', {'positionMs': pos.inMilliseconds});

  Future<void> setSpeed(double speed) =>
      _methods.invokeMethod('setSpeed', {'speed': speed});

  Future<void> setResizeMode(String mode) =>
      _methods.invokeMethod('setResizeMode', {'mode': mode});

  Future<void> setAudioMode(String mode) =>
      _methods.invokeMethod('setAudioMode', {'mode': mode});

  Future<void> pushDubChunk({
    required int chunkIndex,
    required int startMs,
    required int endMs,
    required String audioBase64,
  }) =>
      _methods.invokeMethod('pushDubChunk', {
        'chunkIndex': chunkIndex,
        'startMs': startMs,
        'endMs': endMs,
        'audioBase64': audioBase64,
      });

  Future<void> clearDubChunks() => _methods.invokeMethod('clearDubChunks');

  void dispose() {
    _sub?.cancel();
    _eventController.close();
  }
}
