import 'package:flutter/material.dart';
import '../models/app_settings.dart';
import '../theme/dub_theme.dart';

class SettingsScreen extends StatefulWidget {
  final AppSettings initial;
  const SettingsScreen({super.key, required this.initial});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final _urlCtrl = TextEditingController(text: widget.initial.backendBaseUrl);
  late String _lang = widget.initial.defaultTargetLanguage;
  late String _translator = widget.initial.translatorEngine;
  late bool _preserveBgm = widget.initial.preserveBgm;
  late bool _autoDetect = widget.initial.autoDetectOnOpen;
  late double _chunkSec = widget.initial.chunkSeconds;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('DubPlayer AI Settings')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            controller: _urlCtrl,
            decoration: InputDecoration(
              labelText: 'FastAPI Backend URL',
              helperText: 'Use http://10.0.2.2:8000 for emulator, or your PC LAN IP on phone',
              filled: true,
              fillColor: DubTheme.surface,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
            ),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            value: _lang,
            decoration: InputDecoration(
              labelText: 'Default Dub Language',
              filled: true,
              fillColor: DubTheme.surface,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
            ),
            items: const [
              DropdownMenuItem(value: 'hi', child: Text('🇮🇳 Hindi (हिन्दी)')),
              DropdownMenuItem(value: 'en', child: Text('🇬🇧 English')),
              DropdownMenuItem(value: 'mr', child: Text('🇮🇳 Marathi (मराठी)')),
              DropdownMenuItem(value: 'ta', child: Text('🇮🇳 Tamil (தமிழ்)')),
              DropdownMenuItem(value: 'te', child: Text('🇮🇳 Telugu (తెలుగు)')),
            ],
            onChanged: (v) => setState(() => _lang = v ?? 'hi'),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            value: _translator,
            decoration: InputDecoration(
              labelText: 'Translation Engine',
              filled: true,
              fillColor: DubTheme.surface,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
            ),
            items: const [
              DropdownMenuItem(value: 'auto', child: Text('Auto (Fastest Available)')),
              DropdownMenuItem(value: 'google', child: Text('Google Translate (~250ms)')),
              DropdownMenuItem(value: 'gemini', child: Text('Google Gemini')),
              DropdownMenuItem(value: 'ollama', child: Text('Ollama Local LLM')),
            ],
            onChanged: (v) => setState(() => _translator = v ?? 'auto'),
          ),
          const SizedBox(height: 12),
          SwitchListTile(
            title: const Text('Auto-detect language on video open'),
            value: _autoDetect,
            activeColor: DubTheme.cyan,
            onChanged: (v) => setState(() => _autoDetect = v),
          ),
          SwitchListTile(
            title: const Text('Preserve background music & SFX'),
            value: _preserveBgm,
            activeColor: DubTheme.cyan,
            onChanged: (v) => setState(() => _preserveBgm = v),
          ),
          const SizedBox(height: 8),
          Text('Live Window Size: ${_chunkSec.toStringAsFixed(1)}s (target 2–5s latency)',
              style: const TextStyle(color: DubTheme.textMuted, fontSize: 13)),
          Slider(
            value: _chunkSec,
            min: 2.0,
            max: 6.0,
            divisions: 20,
            activeColor: DubTheme.cyan,
            onChanged: (v) => setState(() => _chunkSec = v),
          ),
          const SizedBox(height: 20),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: DubTheme.cyan,
              foregroundColor: const Color(0xFF06101C),
              padding: const EdgeInsets.symmetric(vertical: 14),
            ),
            onPressed: () {
              Navigator.of(context).pop(
                widget.initial.copyWith(
                  backendBaseUrl: _urlCtrl.text.trim(),
                  defaultTargetLanguage: _lang,
                  translatorEngine: _translator,
                  preserveBgm: _preserveBgm,
                  autoDetectOnOpen: _autoDetect,
                  chunkSeconds: _chunkSec,
                ),
              );
            },
            child: const Text('Save Settings',
                style: TextStyle(fontWeight: FontWeight.w800)),
          ),
        ],
      ),
    );
  }
}
