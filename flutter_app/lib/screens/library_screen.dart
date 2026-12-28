import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../models/app_settings.dart';
import '../models/dub_models.dart';
import '../services/dub_api_service.dart';
import '../services/settings_service.dart';
import '../theme/dub_theme.dart';
import 'player_screen.dart';
import 'settings_screen.dart';

class LibraryScreen extends StatefulWidget {
  const LibraryScreen({super.key});

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}

class _LibraryScreenState extends State<LibraryScreen> {
  final _settingsService = SettingsService();
  AppSettings _settings = const AppSettings();
  List<VideoItem> _videos = [];
  List<LanguageOption> _languages = [];
  String _statusText = 'Connecting to AI backend...';
  bool _connected = false;
  bool _loading = true;
  bool _uploading = false;

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    _settings = await _settingsService.load();
    await _refresh();
  }

  Future<void> _refresh() async {
    setState(() => _loading = true);
    final api = DubApiService(_settings);
    try {
      final h = await api.health();
      final vids = await api.listVideos();
      final langs = await api.listLanguages();
      setState(() {
        _connected = true;
        _videos = vids;
        _languages = langs;
        _statusText = h['cuda_available'] == true
            ? 'GPU Ready • ${h['gpu_name']}'
            : 'Online • Whisper ${h['whisper_model']}';
      });
    } catch (e) {
      setState(() {
        _connected = false;
        _statusText = 'Backend offline (${_settings.backendBaseUrl})';
      });
    } finally {
      setState(() => _loading = false);
    }
  }

  Future<void> _pickAndUploadLocalVideo() async {
    final res = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['mp4', 'mkv', 'avi', 'mov', 'webm', 'm4v', 'ts'],
    );
    if (res == null || res.files.single.path == null) return;
    final file = File(res.files.single.path!);

    setState(() => _uploading = true);
    try {
      final api = DubApiService(_settings);
      final uploaded = await api.uploadLocalVideo(file);
      await _refresh();
      if (!mounted) return;
      _openPlayer(uploaded);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Upload failed: $e')),
      );
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  void _openPlayer(VideoItem video) {
    Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => PlayerScreen(
          video: video,
          settings: _settings,
          languages: _languages,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            Container(
              width: 34,
              height: 34,
              decoration: BoxDecoration(
                gradient: const LinearGradient(
                  colors: [DubTheme.cyan, DubTheme.indigo],
                ),
                borderRadius: BorderRadius.circular(10),
              ),
              child: const Center(
                child: Text(
                  'DP',
                  style: TextStyle(
                    color: Color(0xFF06101C),
                    fontWeight: FontWeight.w900,
                    fontSize: 13,
                  ),
                ),
              ),
            ),
            const SizedBox(width: 10),
            const Text('DubPlayer '),
            const Text('AI', style: TextStyle(color: DubTheme.cyan)),
          ],
        ),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _refresh,
          ),
          IconButton(
            icon: const Icon(Icons.settings_rounded),
            onPressed: () async {
              final updated = await Navigator.of(context).push<AppSettings>(
                MaterialPageRoute(
                  builder: (_) => SettingsScreen(initial: _settings),
                ),
              );
              if (updated != null) {
                await _settingsService.save(updated);
                _settings = updated;
                _refresh();
              }
            },
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        backgroundColor: DubTheme.cyan,
        foregroundColor: const Color(0xFF06101C),
        onPressed: _uploading ? null : _pickAndUploadLocalVideo,
        icon: _uploading
            ? const SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Icon(Icons.video_library_rounded),
        label: Text(_uploading ? 'Uploading...' : 'Open Video'),
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 6, 16, 96),
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              decoration: BoxDecoration(
                color: _connected
                    ? DubTheme.emerald.withOpacity(0.10)
                    : DubTheme.amber.withOpacity(0.10),
                borderRadius: BorderRadius.circular(14),
                border: Border.all(
                  color: _connected
                      ? DubTheme.emerald.withOpacity(0.35)
                      : DubTheme.amber.withOpacity(0.35),
                ),
              ),
              child: Row(
                children: [
                  Icon(
                    _connected ? Icons.bolt_rounded : Icons.cloud_off_rounded,
                    color: _connected ? DubTheme.emerald : DubTheme.amber,
                    size: 18,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      _statusText,
                      style: const TextStyle(
                        fontSize: 12.5,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Text(
              'Videos Ready for Live AI Dubbing',
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: DubTheme.textMuted,
              ),
            ),
            const SizedBox(height: 10),
            if (_loading)
              const Padding(
                padding: EdgeInsets.all(40),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_videos.isEmpty)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    children: [
                      const Icon(Icons.movie_filter_rounded,
                          size: 44, color: DubTheme.cyan),
                      const SizedBox(height: 10),
                      const Text('No videos yet',
                          style: TextStyle(
                              fontWeight: FontWeight.w700, fontSize: 16)),
                      const SizedBox(height: 4),
                      Text(
                        _connected
                            ? 'Tap "Open Video" to play MP4, MKV, or AVI with real-time AI dubbing.'
                            : 'Check your backend URL in Settings and pull to refresh.',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                            color: DubTheme.textMuted, fontSize: 13),
                      ),
                    ],
                  ),
                ),
              )
            else
              ..._videos.map(
                (v) => Card(
                  margin: const EdgeInsets.only(bottom: 10),
                  child: ListTile(
                    contentPadding: const EdgeInsets.symmetric(
                        horizontal: 14, vertical: 8),
                    leading: Container(
                      width: 64,
                      height: 48,
                      decoration: BoxDecoration(
                        gradient: const LinearGradient(
                          colors: [Color(0xFF172554), Color(0xFF0E7490)],
                        ),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: const Icon(Icons.play_arrow_rounded,
                          color: Colors.white, size: 30),
                    ),
                    title: Text(
                      v.filename,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    subtitle: Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(
                        '${v.formattedDuration} • ${v.width}×${v.height} • ${v.audioCodec.toUpperCase()}',
                        style: const TextStyle(
                            color: DubTheme.textMuted, fontSize: 12),
                      ),
                    ),
                    trailing: const Icon(Icons.chevron_right_rounded,
                        color: DubTheme.cyan),
                    onTap: () => _openPlayer(v),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
