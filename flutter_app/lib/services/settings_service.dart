import 'package:shared_preferences/shared_preferences.dart';
import '../models/app_settings.dart';

class SettingsService {
  static const _kUrl = 'backend_base_url';
  static const _kLang = 'default_target_lang';
  static const _kTrans = 'translator_engine';
  static const _kBgm = 'preserve_bgm';
  static const _kBgmGain = 'bgm_gain';
  static const _kDuck = 'duck_amount';
  static const _kChunk = 'chunk_seconds';
  static const _kAutoDetect = 'auto_detect_on_open';

  Future<AppSettings> load() async {
    final p = await SharedPreferences.getInstance();
    return AppSettings(
      backendBaseUrl: p.getString(_kUrl) ?? 'http://10.0.2.2:8000',
      defaultTargetLanguage: p.getString(_kLang) ?? 'hi',
      translatorEngine: p.getString(_kTrans) ?? 'auto',
      preserveBgm: p.getBool(_kBgm) ?? true,
      bgmGain: p.getDouble(_kBgmGain) ?? 0.85,
      duckAmount: p.getDouble(_kDuck) ?? 0.45,
      chunkSeconds: p.getDouble(_kChunk) ?? 3.2,
      autoDetectOnOpen: p.getBool(_kAutoDetect) ?? true,
    );
  }

  Future<void> save(AppSettings s) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_kUrl, s.backendBaseUrl);
    await p.setString(_kLang, s.defaultTargetLanguage);
    await p.setString(_kTrans, s.translatorEngine);
    await p.setBool(_kBgm, s.preserveBgm);
    await p.setDouble(_kBgmGain, s.bgmGain);
    await p.setDouble(_kDuck, s.duckAmount);
    await p.setDouble(_kChunk, s.chunkSeconds);
    await p.setBool(_kAutoDetect, s.autoDetectOnOpen);
  }
}
