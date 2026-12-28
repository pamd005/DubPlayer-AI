import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:screen_brightness/screen_brightness.dart';
import 'package:volume_controller/volume_controller.dart';
import 'package:wakelock_plus/wakelock_plus.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../models/app_settings.dart';
import '../models/dub_models.dart';
import '../services/dub_api_service.dart';
import '../services/media3_player_controller.dart';
import '../theme/dub_theme.dart';
import '../widgets/dub_control_sheet.dart';
import '../widgets/language_detect_dialog.dart';
import '../widgets/voice_clone_consent_dialog.dart';

class PlayerScreen extends StatefulWidget {
  final VideoItem video;
  final AppSettings settings;
  final List<LanguageOption> languages;

  const PlayerScreen({
    super.key,
    required this.video,
    required this.settings,
    required this.languages,
  });

  @override
  State<PlayerScreen> createState() => _PlayerScreenState();
}

class _PlayerScreenState extends State<PlayerScreen> {
  late final DubApiService _api = DubApiService(widget.settings);
  Media3PlayerController? _controller;
  StreamSubscription? _playerEventSub;
  WebSocketChannel? _ws;
  StreamSubscription? _wsSub;
  String? _sessionId;

  bool _showOverlay = true;
  bool _locked = false;
  bool _isPlaying = false;
  int _positionMs = 0;
  int _durationMs = 0;
  String _resizeMode = 'fit';

  // Live dubbing state
  String _audioMode = 'original'; // 'original' | 'dubbed'
  String _sourceLang = 'en';
  late String _targetLang = widget.settings.defaultTargetLanguage;
  bool _voiceCloneConsent = false;
  late bool _preserveBgm = widget.settings.preserveBgm;
  late double _bgmGain = widget.settings.bgmGain;
  late double _duckAmount = widget.settings.duckAmount;
  bool _bufferingDub = false;
  String _statusBanner = '';

  final Map<int, DubChunk> _chunks = {};
  PipelineTelemetry? _lastTelemetry;

  // MX Player-style gesture feedback
  String? _gestureHud;
  Timer? _hudTimer;
  double _currentBrightness = 0.5;
  double _currentVolume = 0.5;

  @override
  void initState() {
    super.initState();
    SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
    SystemChrome.setPreferredOrientations([
      DeviceOrientation.landscapeLeft,
      DeviceOrientation.landscapeRight,
      DeviceOrientation.portraitUp,
    ]);
    WakelockPlus.enable();
    _initDeviceControls();

    if (widget.settings.autoDetectOnOpen) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _detectLanguage());
    }
  }

  Future<void> _initDeviceControls() async {
    try {
      _currentBrightness = await ScreenBrightness.instance.application;
    } catch (_) {}
    try {
      _currentVolume = await VolumeController().getVolume();
    } catch (_) {}
  }

  @override
  void dispose() {
    _stopLiveDub();
    _hudTimer?.cancel();
    _playerEventSub?.cancel();
    _controller?.dispose();
    WakelockPlus.disable();
    SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    super.dispose();
  }

  void _onPlatformViewCreated(int id) {
    _controller = Media3PlayerController(id);
    _playerEventSub = _controller!.events.listen((ev) {
      if (!mounted) return;
      if (ev.type == 'position') {
        setState(() {
          _positionMs = ev.positionMs;
          if (ev.durationMs > 0) _durationMs = ev.durationMs;
          _isPlaying = ev.isPlaying;
        });
      } else if (ev.type == 'playing') {
        setState(() => _isPlaying = ev.isPlaying);
      }
    });
  }

  Future<void> _detectLanguage() async {
    setState(() {
      _bufferingDub = true;
      _statusBanner = 'Detecting spoken language...';
    });
    try {
      final res = await _api.detectLanguage(widget.video.videoId);
      if (!mounted) return;
      setState(() {
        _sourceLang = res.language;
        _bufferingDub = false;
      });

      final choice = await showLanguageDetectDialog(
        context,
        result: res,
        initialCloneConsent: _voiceCloneConsent,
      );
      if (choice != null && mounted) {
        setState(() {
          _targetLang = choice.targetLanguage;
          _voiceCloneConsent = choice.voiceCloneConsent;
        });
        await _startLiveDub();
      }
    } catch (e) {
      if (mounted) {
        setState(() => _bufferingDub = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Language detection failed: $e')),
        );
      }
    }
  }

  Future<void> _startLiveDub() async {
    await _stopLiveDub(switchToOriginal: false);
    setState(() {
      _bufferingDub = true;
      _statusBanner = 'Starting live AI dubbing...';
      _chunks.clear();
    });

    final sess = await _api.createSession(
      videoId: widget.video.videoId,
      sourceLanguage: _sourceLang,
      targetLanguage: _targetLang,
      voiceCloningConsent: _voiceCloneConsent,
      preserveBgm: _preserveBgm,
      bgmGain: _bgmGain,
      duckAmount: _duckAmount,
      translatorEngine: widget.settings.translatorEngine,
      chunkSeconds: widget.settings.chunkSeconds,
    );
    _sessionId = sess['session_id'] as String;
    _ws = _api.connectDubSocket(sess['ws_url'] as String);

    await _setAudioMode('dubbed');

    var gotFirstChunk = false;
    _wsSub = _ws!.stream.listen((raw) async {
      final data = jsonDecode(raw as String) as Map<String, dynamic>;
      final type = data['type']?.toString() ?? '';
      if (type == 'dub_chunk') {
        final chunk = DubChunk.fromJson(data);
        _chunks[chunk.chunkIndex] = chunk;
        await _controller?.pushDubChunk(
          chunkIndex: chunk.chunkIndex,
          startMs: (chunk.startSec * 1000).round(),
          endMs: (chunk.endSec * 1000).round(),
          audioBase64: chunk.audioBase64,
        );
        if (!mounted) return;
        setState(() {
          _lastTelemetry = chunk.telemetry;
          if (!gotFirstChunk) {
            gotFirstChunk = true;
            _bufferingDub = false;
            _controller?.play();
          }
        });
      } else if (type == 'error') {
        if (mounted) {
          setState(() => _bufferingDub = false);
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('Dubbing error: ${data['message']}')),
          );
        }
      }
    });

    _ws!.sink.add(jsonEncode({
      'action': 'start',
      'position_sec': _positionMs / 1000.0,
    }));
  }

  Future<void> _stopLiveDub({bool switchToOriginal = true}) async {
    await _wsSub?.cancel();
    _wsSub = null;
    await _ws?.sink.close();
    _ws = null;
    if (_sessionId != null) {
      unawaited(_api.closeSession(_sessionId!));
      _sessionId = null;
    }
    await _controller?.clearDubChunks();
    if (switchToOriginal) {
      await _setAudioMode('original');
    }
  }

  Future<void> _setAudioMode(String mode) async {
    setState(() => _audioMode = mode);
    await _controller?.setAudioMode(mode);
  }

  void _sendConfigUpdate({bool restart = false}) {
    if (_ws == null) return;
    final msg = <String, dynamic>{
      'action': 'update_config',
      'target_language': _targetLang,
      'voice_cloning_consent': _voiceCloneConsent,
      'preserve_bgm': _preserveBgm,
      'bgm_gain': _bgmGain,
      'duck_amount': _duckAmount,
    };
    if (restart) {
      _chunks.clear();
      _controller?.clearDubChunks();
      msg['position_sec'] = _positionMs / 1000.0;
    }
    _ws!.sink.add(jsonEncode(msg));
  }

  void _showGestureHud(String text) {
    setState(() => _gestureHud = text);
    _hudTimer?.cancel();
    _hudTimer = Timer(const Duration(milliseconds: 900), () {
      if (mounted) setState(() => _gestureHud = null);
    });
  }

  void _openDubSheet() {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => StatefulBuilder(
        builder: (ctx, setSheet) => DubControlSheet(
          audioMode: _audioMode,
          sourceLang: _sourceLang,
          targetLang: _targetLang,
          languages: widget.languages,
          voiceCloneConsent: _voiceCloneConsent,
          preserveBgm: _preserveBgm,
          bgmGain: _bgmGain,
          duckAmount: _duckAmount,
          lastTelemetry: _lastTelemetry,
          onAudioModeChanged: (m) async {
            await _setAudioMode(m);
            if (m == 'dubbed' && _ws == null) {
              await _startLiveDub();
            }
            setSheet(() {});
          },
          onTargetLangChanged: (l) {
            setState(() => _targetLang = l);
            setSheet(() {});
            _sendConfigUpdate(restart: true);
          },
          onCloneToggled: (want) async {
            if (want) {
              final ok = await showVoiceCloneConsentDialog(context);
              if (!ok) return;
              setState(() => _voiceCloneConsent = true);
            } else {
              setState(() => _voiceCloneConsent = false);
              _ws?.sink.add(jsonEncode({'action': 'revoke_consent'}));
            }
            setSheet(() {});
            _sendConfigUpdate(restart: true);
          },
          onPreserveBgmChanged: (v) {
            setState(() => _preserveBgm = v);
            setSheet(() {});
            _sendConfigUpdate(restart: true);
          },
          onBgmGainChanged: (v) {
            setState(() => _bgmGain = v);
            setSheet(() {});
            _sendConfigUpdate();
          },
          onDuckAmountChanged: (v) {
            setState(() => _duckAmount = v);
            setSheet(() {});
            _sendConfigUpdate();
          },
        ),
      ),
    );
  }

  DubChunk? get _activeChunk {
    final sec = _positionMs / 1000.0;
    for (final c in _chunks.values) {
      if (sec >= c.startSec && sec <= c.endSec) return c;
    }
    return null;
  }

  String _fmt(int ms) {
    final total = (ms ~/ 1000).clamp(0, 99999);
    final m = (total ~/ 60).toString().padLeft(2, '0');
    final s = (total % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  @override
  Widget build(BuildContext context) {
    final streamUri = _api.absoluteStreamUrl(widget.video);
    final activeSub = _activeChunk;
    final size = MediaQuery.of(context).size;

    return Scaffold(
      backgroundColor: Colors.black,
      body: GestureDetector(
        onTap: () => setState(() => _showOverlay = !_showOverlay),
        onDoubleTapDown: (d) {
          if (_locked) return;
          final isLeft = d.localPosition.dx < size.width / 2;
          final delta = isLeft ? -10000 : 10000;
          final target = (_positionMs + delta).clamp(0, _durationMs);
          _controller?.seekTo(Duration(milliseconds: target));
          _ws?.sink.add(jsonEncode({
            'action': 'seek',
            'position_sec': target / 1000.0,
          }));
          _showGestureHud(isLeft ? '« -10s' : '+10s »');
        },
        onVerticalDragUpdate: (d) {
          if (_locked) return;
          final isLeft = d.localPosition.dx < size.width / 2;
          final delta = -d.delta.dy / 300.0;
          if (isLeft) {
            _currentBrightness = (_currentBrightness + delta).clamp(0.05, 1.0);
            ScreenBrightness.instance.setApplicationScreenBrightness(_currentBrightness);
            _showGestureHud('☀ ${(_currentBrightness * 100).round()}%');
          } else {
            _currentVolume = (_currentVolume + delta).clamp(0.0, 1.0);
            VolumeController().setVolume(_currentVolume);
            _showGestureHud('🔊 ${(_currentVolume * 100).round()}%');
          }
        },
        child: Stack(
          fit: StackFit.expand,
          children: [
            // Native AndroidX Media3 / ExoPlayer View
            if (defaultTargetPlatform == TargetPlatform.android)
              AndroidView(
                viewType: 'com.dubplayer.ai/media3_player',
                creationParams: {'uri': streamUri, 'autoPlay': true},
                creationParamsCodec: const StandardMessageCodec(),
                onPlatformViewCreated: _onPlatformViewCreated,
              )
            else
              Center(
                child: Text(
                  'Android Media3/ExoPlayer runs on Android devices.\nStream: $streamUri',
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: DubTheme.textMuted),
                ),
              ),

            // Dual live subtitles
            if (_audioMode == 'dubbed' && activeSub != null && activeSub.hasSpeech)
              Positioned(
                left: 28,
                right: 28,
                bottom: _showOverlay ? 112 : 34,
                child: Column(
                  children: [
                    Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 12, vertical: 5),
                      decoration: BoxDecoration(
                        color: Colors.black.withOpacity(0.75),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text(
                        activeSub.translatedText,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.w700,
                          color: Colors.white,
                        ),
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      activeSub.originalText,
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        fontSize: 12.5,
                        color: Color(0xCCCBD5E1),
                        shadows: [Shadow(color: Colors.black, blurRadius: 6)],
                      ),
                    ),
                  ],
                ),
              ),

            // Gesture HUD
            if (_gestureHud != null)
              Center(
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
                  decoration: BoxDecoration(
                    color: Colors.black.withOpacity(0.75),
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: DubTheme.cyan.withOpacity(0.5)),
                  ),
                  child: Text(
                    _gestureHud!,
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.w800,
                      color: DubTheme.cyan,
                    ),
                  ),
                ),
              ),

            // Buffering badge
            if (_bufferingDub)
              Center(
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
                  decoration: BoxDecoration(
                    color: const Color(0xE00A0F1C),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: DubTheme.cyan.withOpacity(0.45)),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: DubTheme.cyan,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Text(
                        _statusBanner,
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                    ],
                  ),
                ),
              ),

            // Overlay controls
            if (_showOverlay)
              Positioned.fill(
                child: Container(
                  decoration: const BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        Color(0xC004070E),
                        Colors.transparent,
                        Colors.transparent,
                        Color(0xD804070E),
                      ],
                    ),
                  ),
                  child: SafeArea(
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        // Top bar
                        Padding(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 10, vertical: 6),
                          child: Row(
                            children: [
                              IconButton(
                                icon: const Icon(Icons.arrow_back_rounded),
                                onPressed: () => Navigator.of(context).pop(),
                              ),
                              Expanded(
                                child: Text(
                                  widget.video.filename,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w700,
                                    fontSize: 15,
                                  ),
                                ),
                              ),
                              if (!_locked) ...[
                                ActionChip(
                                  backgroundColor: _audioMode == 'dubbed'
                                      ? DubTheme.cyan.withOpacity(0.22)
                                      : Colors.white12,
                                  side: BorderSide(
                                    color: _audioMode == 'dubbed'
                                        ? DubTheme.cyan
                                        : Colors.white24,
                                  ),
                                  label: Text(
                                    _audioMode == 'dubbed'
                                        ? 'DUB • ${_targetLang.toUpperCase()}'
                                        : 'ORIGINAL',
                                    style: TextStyle(
                                      fontSize: 11,
                                      fontWeight: FontWeight.w800,
                                      color: _audioMode == 'dubbed'
                                          ? DubTheme.cyan
                                          : Colors.white,
                                    ),
                                  ),
                                  onPressed: () {
                                    if (_audioMode == 'dubbed') {
                                      _setAudioMode('original');
                                    } else if (_ws != null) {
                                      _setAudioMode('dubbed');
                                    } else {
                                      _startLiveDub();
                                    }
                                  },
                                ),
                                IconButton(
                                  tooltip: 'Auto Detect Language',
                                  icon: const Icon(Icons.translate_rounded,
                                      color: DubTheme.cyan),
                                  onPressed: _detectLanguage,
                                ),
                                IconButton(
                                  tooltip: 'Dubbing Controls',
                                  icon: const Icon(Icons.tune_rounded),
                                  onPressed: _openDubSheet,
                                ),
                              ],
                              IconButton(
                                icon: Icon(_locked
                                    ? Icons.lock_rounded
                                    : Icons.lock_open_rounded),
                                onPressed: () =>
                                    setState(() => _locked = !_locked),
                              ),
                            ],
                          ),
                        ),

                        // Bottom bar
                        if (!_locked)
                          Padding(
                            padding: const EdgeInsets.fromLTRB(14, 0, 14, 10),
                            child: Column(
                              children: [
                                Row(
                                  children: [
                                    Text(_fmt(_positionMs),
                                        style: const TextStyle(fontSize: 12)),
                                    Expanded(
                                      child: Slider(
                                        value: _positionMs
                                            .clamp(0, _durationMs > 0 ? _durationMs : 1)
                                            .toDouble(),
                                        max: (_durationMs > 0 ? _durationMs : 1)
                                            .toDouble(),
                                        activeColor: DubTheme.cyan,
                                        onChanged: (v) {
                                          _controller?.seekTo(
                                            Duration(milliseconds: v.round()),
                                          );
                                          _ws?.sink.add(jsonEncode({
                                            'action': 'seek',
                                            'position_sec': v / 1000.0,
                                          }));
                                        },
                                      ),
                                    ),
                                    Text(_fmt(_durationMs),
                                        style: const TextStyle(fontSize: 12)),
                                  ],
                                ),
                                Row(
                                  mainAxisAlignment:
                                      MainAxisAlignment.spaceBetween,
                                  children: [
                                    Row(
                                      children: [
                                        IconButton(
                                          icon: Icon(_isPlaying
                                              ? Icons.pause_rounded
                                              : Icons.play_arrow_rounded),
                                          iconSize: 30,
                                          onPressed: () => _isPlaying
                                              ? _controller?.pause()
                                              : _controller?.play(),
                                        ),
                                        IconButton(
                                          icon: const Icon(
                                              Icons.replay_10_rounded),
                                          onPressed: () => _controller?.seekTo(
                                            Duration(
                                              milliseconds: (_positionMs - 10000)
                                                  .clamp(0, _durationMs),
                                            ),
                                          ),
                                        ),
                                        IconButton(
                                          icon: const Icon(
                                              Icons.forward_10_rounded),
                                          onPressed: () => _controller?.seekTo(
                                            Duration(
                                              milliseconds: (_positionMs + 10000)
                                                  .clamp(0, _durationMs),
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                    Row(
                                      children: [
                                        if (_lastTelemetry != null)
                                          Text(
                                            '${_lastTelemetry!.totalMs.round()}ms',
                                            style: const TextStyle(
                                              fontSize: 11,
                                              color: DubTheme.cyan,
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                        IconButton(
                                          tooltip: 'Aspect Ratio',
                                          icon: const Icon(
                                              Icons.aspect_ratio_rounded),
                                          onPressed: () {
                                            final next = _resizeMode == 'fit'
                                                ? 'crop'
                                                : _resizeMode == 'crop'
                                                    ? 'fill'
                                                    : 'fit';
                                            _resizeMode = next;
                                            _controller?.setResizeMode(next);
                                            _showGestureHud(
                                                'Aspect: ${next.toUpperCase()}');
                                          },
                                        ),
                                      ],
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
