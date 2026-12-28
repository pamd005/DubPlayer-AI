class LanguageOption {
  final String code;
  final String name;
  final String nativeName;
  final String flag;
  final bool featured;
  final String voiceFemale;
  final String voiceMale;

  const LanguageOption({
    required this.code,
    required this.name,
    required this.nativeName,
    required this.flag,
    this.featured = false,
    this.voiceFemale = '',
    this.voiceMale = '',
  });

  factory LanguageOption.fromJson(Map<String, dynamic> j) => LanguageOption(
        code: j['code'] ?? 'hi',
        name: j['name'] ?? 'Hindi',
        nativeName: j['native_name'] ?? '',
        flag: j['flag'] ?? '🌐',
        featured: j['featured'] == true,
        voiceFemale: j['voice_female'] ?? '',
        voiceMale: j['voice_male'] ?? '',
      );
}

class VideoItem {
  final String videoId;
  final String filename;
  final int sizeBytes;
  final double durationSec;
  final int width;
  final int height;
  final String videoCodec;
  final String audioCodec;
  final String streamUrl;
  final bool isSample;
  final String? localPath;

  const VideoItem({
    required this.videoId,
    required this.filename,
    required this.sizeBytes,
    required this.durationSec,
    this.width = 0,
    this.height = 0,
    this.videoCodec = '',
    this.audioCodec = '',
    this.streamUrl = '',
    this.isSample = false,
    this.localPath,
  });

  factory VideoItem.fromJson(Map<String, dynamic> j) => VideoItem(
        videoId: j['video_id'] ?? '',
        filename: j['filename'] ?? 'video.mp4',
        sizeBytes: (j['size_bytes'] as num?)?.toInt() ?? 0,
        durationSec: (j['duration_sec'] as num?)?.toDouble() ?? 0.0,
        width: (j['width'] as num?)?.toInt() ?? 0,
        height: (j['height'] as num?)?.toInt() ?? 0,
        videoCodec: j['video_codec'] ?? '',
        audioCodec: j['audio_codec'] ?? '',
        streamUrl: j['stream_url'] ?? '',
        isSample: j['is_sample'] == true,
      );

  String get formattedDuration {
    final total = durationSec.round();
    final m = (total ~/ 60).toString().padLeft(2, '0');
    final s = (total % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }
}

class DetectLanguageResult {
  final String videoId;
  final String language;
  final String languageName;
  final double confidence;
  final String prompt;
  final String sampleText;
  final String speakerGenderHint;
  final double speakerPitchHz;
  final List<LanguageOption> suggestedTargets;

  const DetectLanguageResult({
    required this.videoId,
    required this.language,
    required this.languageName,
    required this.confidence,
    required this.prompt,
    this.sampleText = '',
    this.speakerGenderHint = 'neutral',
    this.speakerPitchHz = 0,
    this.suggestedTargets = const [],
  });

  factory DetectLanguageResult.fromJson(Map<String, dynamic> j) =>
      DetectLanguageResult(
        videoId: j['video_id'] ?? '',
        language: j['language'] ?? 'en',
        languageName: j['language_name'] ?? 'English',
        confidence: (j['confidence'] as num?)?.toDouble() ?? 0.0,
        prompt: j['prompt'] ??
            'Detected Language: English. Which language would you like to hear?',
        sampleText: j['sample_text'] ?? '',
        speakerGenderHint: j['speaker_gender_hint'] ?? 'neutral',
        speakerPitchHz: (j['speaker_pitch_hz'] as num?)?.toDouble() ?? 0.0,
        suggestedTargets: (j['suggested_targets'] as List? ?? [])
            .map((e) => LanguageOption.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class PipelineTelemetry {
  final double separateMs;
  final double asrMs;
  final double translateMs;
  final double ttsMs;
  final double cloneMs;
  final double mixMs;
  final double totalMs;

  const PipelineTelemetry({
    this.separateMs = 0,
    this.asrMs = 0,
    this.translateMs = 0,
    this.ttsMs = 0,
    this.cloneMs = 0,
    this.mixMs = 0,
    this.totalMs = 0,
  });

  factory PipelineTelemetry.fromJson(Map<String, dynamic> j) =>
      PipelineTelemetry(
        separateMs: (j['separate_ms'] as num?)?.toDouble() ?? 0,
        asrMs: (j['asr_ms'] as num?)?.toDouble() ?? 0,
        translateMs: (j['translate_ms'] as num?)?.toDouble() ?? 0,
        ttsMs: (j['tts_ms'] as num?)?.toDouble() ?? 0,
        cloneMs: (j['clone_ms'] as num?)?.toDouble() ?? 0,
        mixMs: (j['mix_ms'] as num?)?.toDouble() ?? 0,
        totalMs: (j['total_ms'] as num?)?.toDouble() ?? 0,
      );
}

class DubChunk {
  final int chunkIndex;
  final double startSec;
  final double endSec;
  final String originalText;
  final String translatedText;
  final bool hasSpeech;
  final String voiceUsed;
  final bool voiceCloneApplied;
  final String speakerGender;
  final double speakerPitchHz;
  final String audioBase64;
  final PipelineTelemetry telemetry;

  const DubChunk({
    required this.chunkIndex,
    required this.startSec,
    required this.endSec,
    required this.originalText,
    required this.translatedText,
    required this.hasSpeech,
    required this.voiceUsed,
    required this.voiceCloneApplied,
    required this.speakerGender,
    required this.speakerPitchHz,
    required this.audioBase64,
    required this.telemetry,
  });

  factory DubChunk.fromJson(Map<String, dynamic> j) => DubChunk(
        chunkIndex: (j['chunk_index'] as num?)?.toInt() ?? 0,
        startSec: (j['start_sec'] as num?)?.toDouble() ?? 0,
        endSec: (j['end_sec'] as num?)?.toDouble() ?? 0,
        originalText: j['original_text'] ?? '',
        translatedText: j['translated_text'] ?? '',
        hasSpeech: j['has_speech'] == true,
        voiceUsed: j['voice_used'] ?? 'none',
        voiceCloneApplied: j['voice_clone_applied'] == true,
        speakerGender: j['speaker_gender'] ?? 'neutral',
        speakerPitchHz: (j['speaker_pitch_hz'] as num?)?.toDouble() ?? 0,
        audioBase64: j['audio_base64'] ?? '',
        telemetry: PipelineTelemetry.fromJson(
          (j['telemetry'] as Map<String, dynamic>?) ?? const {},
        ),
      );
}
