import 'package:flutter/material.dart';
import 'screens/library_screen.dart';
import 'theme/dub_theme.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const DubPlayerApp());
}

class DubPlayerApp extends StatelessWidget {
  const DubPlayerApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'DubPlayer AI',
      debugShowCheckedModeBanner: false,
      theme: DubTheme.dark(),
      home: const LibraryScreen(),
    );
  }
}
