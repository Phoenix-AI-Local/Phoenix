"""
Phoenix Code Quality Analyzer
Automatisiert Code-Qualitäts-Checks, Refactoring-Vorschläge und Best-Practice-Erkennung.
"""

import ast
import os
import re
from typing import List, Dict, Any, Optional
from datetime import datetime




class CodeQualityAnalyzer:
    """Analyse Python-Code auf Qualität, Duplikate und Performance-Probleme."""
    
    # Best Practice Patterns
    BEST_PRACTICE_PATTERNS = {
        'missing_type_hints': r'(\bdef\s+\w+\s*\([^)]*\))\s*:',
        'hardcoded_path': r'(?:os\.path\.|re\.sub)(?:\([^)]*["\'][^"\']+["\']|["\'][^"\']+["\'])',
        'unused_import': r'import\s+(\w+)',  # Wird später geprüft
        'magic_number': r'\b(?:[0-9]+\.?[0-9]*)\b(?![a-zA-Z_])',
        'deep_nesting': r'(\s{4,})(?:if|elif|for|while|with|def|class)',
        'long_line': r'.{100,}',
        'duplicate_code': None,  # Wird manuell geprüft
    }
    
    def __init__(self):
        self.stats = {
            'files_analyzed': 0,
            'issues_found': 0,
            'refactoring_suggestions': 0,
            'total_lines': 0,
            'total_issues': 0
        }
    
    def analyze_file(self, file_path: str) -> Dict[str, Any]:
        """Analysiert eine einzelne Python-Datei."""
        issues = []
        suggestions = []
        
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
            lines = content.split('\n')
            self.stats['total_lines'] += len(lines)
        
        # 1. Type Hints Check
        issues.extend(self._check_type_hints(content, lines))
        
        # 2. Magic Number Check  
        issues.extend(self._check_magic_numbers(content, lines))
        
        # 3. Long Line Check
        issues.extend(self._check_long_lines(lines))
        
        # 4. Deep Nesting Check
        issues.extend(self._check_deep_nesting(lines))
        
        # 5. Import Check
        issues.extend(self._check_imports(content, lines))
        
        # 6. Duplikate Erkennung
        suggestions.extend(self._find_duplicates(lines))
        
        self.stats['issues_found'] += len(issues)
        self.stats['refactoring_suggestions'] += len(suggestions)
        
        return {
            'file': file_path,
            'issues': issues,
            'suggestions': suggestions,
            'line_count': len(lines)
        }
    
    def analyze_directory(self, dir_path: str, extensions: tuple = ('.py',)) -> List[Dict[str, Any]]:
        """Analysiert ein gesamtes Verzeichnis rekursiv."""
        results = []
        
        for root, dirs, files in os.walk(dir_path):
            for file in files:
                if file.endswith(extensions):
                    file_path = os.path.join(root, file)
                    try:
                        result = self.analyze_file(file_path)
                        results.append(result)
                        self.stats['files_analyzed'] += 1
                    except Exception as e:
                        print(f"Fehler bei {file_path}: {e}")
        
        return results
    
    def _check_type_hints(self, content: str, lines: List[str]) -> List[Dict[str, Any]]:
        """Prüft auf fehlende Type Hints."""
        issues = []
        
        # Einfache Regex für Funktionen ohne Type Hints
        pattern = r'(\bdef\s+\w+\s*\([^)]*\))\s*:'
        matches = re.findall(pattern, content)
        
        for match in matches:
            # Nur warnen, wenn es wirklich keine Hints gibt (einfache Prüfung)
            if match.strip().endswith(':'):
                issues.append({
                    'type': 'missing_type_hints',
                    'severity': 'warning',
                    'message': 'Fehlende Type Hints in Funktion',
                    'line': None,  # Könnte verbessert werden
                    'suggestion': 'Füge Type Hints hinzu für bessere Dokumentation und IDE-Support'
                })
        
        return issues
    
    def _check_magic_numbers(self, content: str, lines: List[str]) -> List[Dict[str, Any]]:
        """Prüft auf magische Zahlen."""
        issues = []
        
        # Magische Zahlen (außer 0, 1, 2, 100)
        pattern = r'\b(?:[0-9]+\.?[0-9]*)\b(?![a-zA-Z_])'
        matches = re.findall(pattern, content)
        
        for match in matches:
            num = float(match)
            if num not in [0, 1, 2, 100]:
                issues.append({
                    'type': 'magic_number',
                    'severity': 'info',
                    'message': f'Magische Zahl {match} gefunden',
                    'line': None,
                    'suggestion': f'Betrachte eine Konstante: const {match.upper()} = {match}'
                })
        
        return issues
    
    def _check_long_lines(self, lines: List[str]) -> List[Dict[str, Any]]:
        """Prüft auf zu lange Zeilen (>100 Zeichen)."""
        issues = []
        
        for i, line in enumerate(lines, 1):
            if len(line) > 100:
                issues.append({
                    'type': 'long_line',
                    'severity': 'warning',
                    'message': f'Zeile {i} ist {len(line)} Zeichen lang',
                    'line': i,
                    'suggestion': 'Kürze die Zeile mit Zeilenbrüchen oder Extract-Method'
                })
        
        return issues
    
    def _check_deep_nesting(self, lines: List[str]) -> List[Dict[str, Any]]:
        """Prüft auf tiefes Verschachteln (>4 Ebenen)."""
        issues = []
        
        for i, line in enumerate(lines, 1):
            # Zählen von Tabs/Spaces als Indikator für Nesting
            leading_spaces = len(line) - len(line.lstrip())
            estimated_nesting = leading_spaces // 4
            
            if estimated_nesting > 4 and len(line.strip()) > 0:
                issues.append({
                    'type': 'deep_nesting',
                    'severity': 'warning',
                    'message': f'Hohes Nesting-Niveau ({estimated_nesting}) in Zeile {i}',
                    'line': i,
                    'suggestion': 'Verwandle verschachtelte Logik in Guard-Clauseln oder Extract-Method'
                })
        
        return issues
    
    def _check_imports(self, content: str, lines: List[str]) -> List[Dict[str, Any]]:
        """Prüft auf Import-Probleme."""
        issues = []
        
        # Einfache Prüfung auf unnötige Leerzeilen nach Imports
        import_lines = [i for i, line in enumerate(lines) if 'import' in line.lower() or 'from' in line.lower()]
        
        if len(import_lines) > 0:
            # Prüfe ob es Leerzeilen zwischen Imports gibt
            for i in range(1, len(import_lines)):
                if lines[import_lines[i]-1].strip() == '':
                    issues.append({
                        'type': 'unnecessary_blank_line',
                        'severity': 'info',
                        'message': f'Leerzeile nach Import in Zeile {import_lines[i]}',
                        'line': import_lines[i],
                        'suggestion': 'Entferne unnötige Leerzeilen zwischen Imports'
                    })
        
        return issues
    
    def _find_duplicates(self, lines: List[str]) -> List[Dict[str, Any]]:
        """Findet duplizierte Code-Blöcke."""
        suggestions = []
        
        # Einfache Duplikat-Erkennung (3+ gleiche Zeilen hintereinander)
        seen_blocks = {}
        
        for i in range(len(lines) - 2):
            block = '\n'.join(lines[i:i+3])
            if block in seen_blocks:
                # Duplikat gefunden
                suggestions.append({
                    'type': 'duplicate_code',
                    'severity': 'warning',
                    'message': f'Duplizierter Code-Block ab Zeile {i} (auch in Zeile {seen_blocks[block]})',
                    'line': i,
                    'suggestion': 'Faktorisiere den Code in eine gemeinsame Funktion'
                })
            else:
                seen_blocks[block] = i
        
        return suggestions
    
    def get_summary(self) -> Dict[str, Any]:
        """Gibt eine Zusammenfassung der Analyse zurück."""
        return {
            'stats': self.stats,
            'generated_at': datetime.now().isoformat()
        }


class AutoRefactoring:
    """Automatisierte Refactoring-Vorschläge."""
    
    def __init__(self, analyzer: CodeQualityAnalyzer):
        self.analyzer = analyzer
    
    def suggest_type_hints(self, code: str) -> str:
        """Vorschläge für Type Hints generieren."""
        # Einfache Implementierung
        lines = code.split('\n')
        refactored_lines = []
        
        for i, line in enumerate(lines):
            # Prüfe auf Funktion Definitionen ohne Type Hints
            if re.match(r'^(\s*)def\s+\w+', line):
                refactored_lines.append(line)  # Hier würde man Type Hints vorschlagen
            else:
                refactored_lines.append(line)
        
        return '\n'.join(refactored_lines)
    
    def suggest_constant_extraction(self, code: str) -> List[str]:
        """Vorschläge für Konstanten-Extraktion."""
        suggestions = []
        
        # Magische Zahlen finden und als Konstanten vorschlagen
        pattern = r'\b(?:[0-9]+\.?[0-9]*)\b(?![a-zA-Z_])'
        matches = re.findall(pattern, code)
        
        for match in matches:
            num = float(match)
            if num not in [0, 1, 2, 100]:
                suggestions.append(f'const {match.upper()} = {match}')
        
        return suggestions


def analyze_project(project_path: str) -> Dict[str, Any]:
    """Hauptfunktion für Projektanalyse."""
    analyzer = CodeQualityAnalyzer()
    results = analyzer.analyze_directory(project_path)
    
    summary = analyzer.get_summary()
    
    return {
        'results': results,
        'summary': summary
    }


if __name__ == '__main__':
    # Testlauf
    results = analyze_project('modules')
    print(f"Analysiert: {results['summary']['stats']['files_analyzed']} Dateien")
    print(f"Issues gefunden: {results['summary']['stats']['issues_found']}")