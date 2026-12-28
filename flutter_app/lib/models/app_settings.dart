class AppSettings {
  final String backendBaseUrl;
  final String defaultTargetLanguage;
  final String translatorEngine;
  final bool preserveBgm;
  final double bgmGain;
  final double duckAmount;
  final double chunkSeconds;
  final bool autoDetectOnOpen;

  const AppSettings({
    this.backendBaseUrl = 'http://10.0.2.2:8000', // Android emulator -> host PC localhost
    this.defaultTargetLanguage = 'hi',
    this.translatorEngine = 'auto',
    this.preserveBgm = true,
    this.bgmGain = 0.85,
    this.duckAmount = 0.45,
    this.chunkSeconds = 3.2,
    this.autoDetectOnOpen = true,
  });

  String get wsBaseUrl {
    final trimmed = backendBaseUrl.replaceAll(RegExp(r'/+$'), '');
    if (trimmed.startsWith('https://')) {
      return trimmed.replaceFirst('https://', 'wss://');
    }
    return trimmed.replaceFirst('http://', 'ws://');
  }

  AppSettings copyWith({
    String? backendBaseUrl,
    String? defaultTargetLanguage,
    String? translatorEngine,
    bool? preserveBgm,
    double? bgmGain,
    double? duckAmount,
    double? chunkSeconds,
    bool? autoDetectOnOpen,
  }) =>
      AppSettings(
        backendBaseUrl: backendBaseUrl ?? this.backendBaseUrl,
        defaultTargetLanguage:
            defaultTargetLanguage ?? this.defaultTargetLanguage,
        translatorEngine: translatorEngine ?? this.translatorEngine,
        preserveBgm: preserveBgm ?? this.preserveBgm,
        bgmGain: bgmGain ?? this.bgmGain,
        duckAmount: duckAmount ?? this.duckAmount,
        chunkSeconds: chunkSeconds ?? this.chunkSeconds,
        autoDetectOnOpen: autoDetectOnOpen ?? this.autoDetectOnOpen,
      );
}
