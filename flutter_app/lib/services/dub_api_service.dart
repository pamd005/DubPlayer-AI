import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import '../models/app_settings.dart';
import '../models/dub_models.dart';

class DubApiService {
  final AppSettings settings;
  DubApiService(this.settings);

  String get _base => settings.backendBaseUrl.replaceAll(RegExp(r'/+$'), '');

  String absoluteStreamUrl(VideoItem v) {
    if (v.streamUrl.startsWith('http')) return v.streamUrl;
    return '$_base${v.streamUrl}';
  }

  Future<Map<String, dynamic>> health() async {
    final r = await http
        .get(Uri.parse('$_base/api/health'))
        .timeout(const Duration(seconds: 6));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<List<LanguageOption>> listLanguages() async {
    final r = await http.get(Uri.parse('$_base/api/languages'));
    if (r.statusCode != 200) throw Exception('Failed to load languages');
    final list = jsonDecode(r.body) as List;
    return list
        .map((e) => LanguageOption.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<VideoItem>> listVideos() async {
    final r = await http.get(Uri.parse('$_base/api/videos'));
    if (r.statusCode != 200) throw Exception('Failed to load videos');
    final list = jsonDecode(r.body) as List;
    return list
        .map((e) => VideoItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<VideoItem> uploadLocalVideo(File file) async {
    final req =
        http.MultipartRequest('POST', Uri.parse('$_base/api/videos/upload'));
    req.files.add(await http.MultipartFile.fromPath('file', file.path));
    final streamed = await req.send();
    final body = await streamed.stream.bytesToString();
    if (streamed.statusCode != 200) {
      throw Exception('Upload failed: $body');
    }
    return VideoItem.fromJson(jsonDecode(body) as Map<String, dynamic>);
  }

  Future<DetectLanguageResult> detectLanguage(String videoId) async {
    final r = await http
        .post(Uri.parse('$_base/api/videos/$videoId/detect-language'))
        .timeout(const Duration(seconds: 45));
    if (r.statusCode != 200) {
      throw Exception('Language detection failed: ${r.body}');
    }
    return DetectLanguageResult.fromJson(
      jsonDecode(r.body) as Map<String, dynamic>,
    );
  }

  Future<Map<String, dynamic>> createSession({
    required String videoId,
    required String? sourceLanguage,
    required String targetLanguage,
    required bool voiceCloningConsent,
    required bool preserveBgm,
    required double bgmGain,
    required double duckAmount,
    required String translatorEngine,
    required double chunkSeconds,
  }) async {
    final r = await http.post(
      Uri.parse('$_base/api/sessions'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'video_id': videoId,
        'source_language': sourceLanguage,
        'target_language': targetLanguage,
        'voice_cloning_consent': voiceCloningConsent,
        'preserve_bgm': preserveBgm,
        'bgm_gain': bgmGain,
        'duck_amount': duckAmount,
        'translator_engine': translatorEngine,
        'chunk_seconds': chunkSeconds,
      }),
    );
    if (r.statusCode != 200) throw Exception('Failed to create dub session');
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<void> closeSession(String sessionId) async {
    await http.delete(Uri.parse('$_base/api/sessions/$sessionId'));
  }

  WebSocketChannel connectDubSocket(String wsPath) {
    final url = '${settings.wsBaseUrl}$wsPath';
    return WebSocketChannel.connect(Uri.parse(url));
  }
}
