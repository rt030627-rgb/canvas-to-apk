"""Context-local English/Korean strings for the c2a CLI and web pipeline."""
from __future__ import annotations

import contextvars
import json
import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from string import Formatter
from typing import Any, TextIO

SUPPORTED_LANGUAGES = frozenset({"en", "ko"})
DEFAULT_LANGUAGE = "en"

KEYBOARD_ONLY_GUIDANCE_KO_RE = re.compile(
    r"키보드\s*(?:만|전용)|(?:화살표|방향)\s*키.{0,30}(?:로만|만|전용|이동|조작)|"
    r"WASD.{0,30}(?:키보드|로만|이동|조작)"
)
TOUCH_ONLY_GUIDANCE_KO_RE = re.compile(r"터치\s*전용|화면을\s*탭|화면을\s*터치")

# Each catalog uses identical keys; EN is deliberately explicit for validation.
EN: dict[str, str] = {' ACE SID mismatch: Expected=': ' ACE SID mismatch: Expected=',
 ' Cannot execute: ': ' Cannot execute: ',
 ' ConvertSidToStringSidW failed: GetLastError=': ' ConvertSidToStringSidW failed: GetLastError=',
 ' Description': ' Description',
 ' Download': ' Download',
 ' Downloading...': ' Downloading...',
 ' Downloading... ': ' Downloading... ',
 ' English message:  message message message message: ': ' English message:  message message '
                                                         'message message: ',
 ' Error releasing SID string memory: ': ' Error releasing SID string memory: ',
 ' Error uninitializing security descriptor memory: ': ' Error uninitializing security descriptor '
                                                       'memory: ',
 ' Execution failed: ': ' Execution failed: ',
 ' Failed to free SID string memory: GetLastError=': ' Failed to free SID string memory: '
                                                     'GetLastError=',
 ' Failed to free security descriptor memory: GetLastError=': ' Failed to free security descriptor '
                                                              'memory: GetLastError=',
 ' Failed to load the Win32 ACL API: ': ' Failed to load the Win32 ACL API: ',
 ' Failed to restrict access permissions: returncode=': ' Failed to restrict access permissions: '
                                                        'returncode=',
 ' Failed to restrict permissions: ': ' Failed to restrict permissions: ',
 ' GetAce failed: GetLastError=': ' GetAce failed: GetLastError=',
 ' GetAclInformation failed: GetLastError=': ' GetAclInformation failed: GetLastError=',
 ' GetNamedSecurityInfoW failed: Return code=': ' GetNamedSecurityInfoW failed: Return code=',
 ' No DACL.': ' No DACL.',
 ' The ACE has an inheritance flag: AceFlags=0x': ' The ACE has an inheritance flag: AceFlags=0x',
 ' The ACE size is too small to contain the SID: AceSize=': ' The ACE size is too small to contain '
                                                            'the SID: AceSize=',
 ' The ACE type is not ACCESS_ALLOWED_ACE: AceType=': ' The ACE type is not ACCESS_ALLOWED_ACE: '
                                                      'AceType=',
 " The current user's SID could not be verified.": " The current user's SID could not be verified.",
 ' The package has not been installed.': ' The package has not been installed.',
 ' The task may affect app updates or signatures.': ' The task may affect app updates or '
                                                    'signatures.',
 ' Verification failed: ': ' Verification failed: ',
 ' Verified!': ' Verified!',
 ' Win32 DACL revalidation failed: ': ' Win32 DACL revalidation failed: ',
 ' of the package ': ' of the package ',
 '(Empty)': '(Empty)',
 ') must be greater than: ': ') must be greater than: ',
 '-- Check the port value': '-- Check the port value',
 '--package cannot be used with --fresh-package/--package-salt': '--package cannot be used with '
                                                                 '--fresh-package/--package-salt',
 '--package-salt must be used with --fresh-package': '--package-salt must be used with '
                                                     '--fresh-package',
 '--select-scope contains an invalid selector.': '--select-scope contains an invalid selector.',
 '--strict-jsx does not allow a JSX runtime fallback.': '--strict-jsx does not allow a JSX runtime '
                                                        'fallback.',
 '.html or .htm, one file · up to 30 MB': '.html or .htm, one file · up to 30 MB',
 '1. HTML input': '1. HTML input',
 '1–2 character glyph icon': '1–2 character glyph icon',
 '1–2 grapheme emoji icon': '1–2 grapheme emoji icon',
 '2. App options': '2. App options',
 '3 fonts and licenses available (details with --fonts)': '3 fonts and licenses available (details '
                                                          'with --fonts)',
 '3. Progress log': '3. Progress log',
 '390×844 Portrait frame · iframe CSS viewport 390×844px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.': '390×844 '
                                                                                                                                       'Portrait '
                                                                                                                                       'frame '
                                                                                                                                       '· '
                                                                                                                                       'iframe '
                                                                                                                                       'CSS '
                                                                                                                                       'viewport '
                                                                                                                                       '390×844px '
                                                                                                                                       '· '
                                                                                                                                       'displays '
                                                                                                                                       'HTML '
                                                                                                                                       'isolated '
                                                                                                                                       'on '
                                                                                                                                       'a '
                                                                                                                                       'separate '
                                                                                                                                       'origin. '
                                                                                                                                       'Only '
                                                                                                                                       'HTTPS '
                                                                                                                                       'CDNs '
                                                                                                                                       'are '
                                                                                                                                       'allowed.',
 '4-digit hexadecimal salt for recreating the new package': '4-digit hexadecimal salt for '
                                                            'recreating the new package',
 ': New certSha256=': ': New certSha256=',
 ': Status File ': ': Status File ',
 '; Existing installations cannot be updated.': '; Existing installations cannot be updated.',
 '; Java 17 or later is required': '; Java 17 or later is required',
 '; Not a single ACE.': '; Not a single ACE.',
 '; React script: ': '; React script: ',
 '<buildId>Preserve $C2A_HOME/work/': '<buildId>Preserve $C2A_HOME/work/',
 'A color must be #RRGGBB, #AARRGGBB, or a 32-bit integer.': 'A color must be #RRGGBB, #AARRGGBB, '
                                                             'or a 32-bit integer.',
 'A data URI exceeds 100 KB': 'A data URI exceeds 100 KB',
 'A declared permission for internal AndroidX library behavior.': 'A declared permission for '
                                                                  'internal AndroidX library '
                                                                  'behavior.',
 'A fullbleed icon may be clipped at the edges by the circular launcher mask.': 'A fullbleed icon '
                                                                                'may be clipped at '
                                                                                'the edges by the '
                                                                                'circular launcher '
                                                                                'mask.',
 'ANDROID_HOME is not set or the path does not exist.': 'ANDROID_HOME is not set or the path does '
                                                        'not exist.',
 'APK build tools are not installed on this computer. The button installs them from the official distribution.': 'APK '
                                                                                                                 'build '
                                                                                                                 'tools '
                                                                                                                 'are '
                                                                                                                 'not '
                                                                                                                 'installed '
                                                                                                                 'on '
                                                                                                                 'this '
                                                                                                                 'computer. '
                                                                                                                 'The '
                                                                                                                 'button '
                                                                                                                 'installs '
                                                                                                                 'them '
                                                                                                                 'from '
                                                                                                                 'the '
                                                                                                                 'official '
                                                                                                                 'distribution.',
 'APK download started. Check your downloads folder.': 'APK download started. Check your downloads '
                                                       'folder.',
 'APK entries requiring ZIP64-sized fields are not supported.': 'APK entries requiring ZIP64-sized '
                                                                'fields are not supported.',
 'APK installation guide': 'APK installation guide',
 'APK permissions and identity': 'APK permissions and identity',
 'APK size': 'APK size',
 'APK/Report Output Directory': 'APK/Report Output Directory',
 'APKs requiring ZIP64 are not supported.': 'APKs requiring ZIP64 are not supported.',
 'Access Token (automatically generated if omitted)': 'Access Token (automatically generated if '
                                                      'omitted)',
 'Actual': 'Actual',
 'Actual {source} permissions ({count})': 'Actual {source} permissions ({count})',
 'After saving state.json, check the JSON and package key.': 'After saving state.json, check the '
                                                             'JSON and package key.',
 'All': 'All',
 'Allow': 'Allow',
 'Allowed CSS Selectors (Repeatable)': 'Allowed CSS Selectors (Repeatable)',
 'An ARGB color must be within the 32-bit range.': 'An ARGB color must be within the 32-bit range.',
 'An HTML file or pasted HTML is required.': 'An HTML file or pasted HTML is required.',
 'An HTML string is required.': 'An HTML string is required.',
 'An authenticated session is required.': 'An authenticated session is required.',
 'An error occurred during installation: {exc}': 'An error occurred during installation: {exc}',
 'Android backup is disabled in the configuration.': 'Android backup is disabled in the '
                                                     'configuration.',
 'Android backup is enabled in the configuration.': 'Android backup is enabled in the '
                                                    'configuration.',
 'App name': 'App name',
 'App name to display in the launcher': 'App name to display in the launcher',
 'Approximate preview': 'Approximate preview',
 'Automatic': 'Automatic',
 'Background color (optional)': 'Background color (optional)',
 'Bake the template again.': 'Bake the template again.',
 'Binary input contains NUL bytes': 'Binary input contains NUL bytes',
 'Both the package status and the backup are corrupted: ': 'Both the package status and the backup '
                                                           'are corrupted: ',
 'Browser ≠ WebView · localStorage is not supported': 'Browser ≠ WebView · localStorage is not '
                                                      'supported',
 'Build APK': 'Build APK',
 'Build complete · APK ready': 'Build complete · APK ready',
 'Build output file already exists: ': 'Build output file already exists: ',
 'Build report': 'Build report',
 'Build tools are available.': 'Build tools are available.',
 'Build tools must be installed': 'Build tools must be installed',
 'Bundled asset seeking may be limited because <video>/<audio> is present': 'Bundled asset seeking '
                                                                            'may be limited '
                                                                            'because '
                                                                            '<video>/<audio> is '
                                                                            'present',
 'Bundled fonts cannot be used (': 'Bundled fonts cannot be used (',
 'C2A_HOME cannot be placed inside the repository: ': 'C2A_HOME cannot be placed inside the '
                                                      'repository: ',
 'CSS selectorcheck it': 'CSS selectorcheck it',
 'Canceled.': 'Canceled.',
 'Cannot be read as': 'Cannot be read as',
 'Cannot read as UTF-8 (document declares: ': 'Cannot read as UTF-8 (document declares: ',
 'Cannot read input file: ': 'Cannot read input file: ',
 'Canvas-only API detected: ': 'Canvas-only API detected: ',
 'Check 4-byte alignment of STORED entries.': 'Check 4-byte alignment of STORED entries.',
 'Check ANDROID_HOME/PATH or run c2a setup.': 'Check ANDROID_HOME/PATH or run c2a setup.',
 'Check JRE and the official apksigner.jar': 'Check JRE and the official apksigner.jar',
 'Check dog': 'Check dog',
 'Check file access permissions and the path': 'Check file access permissions and the path',
 'Check for PNG/JPEG or 1–2 grapheme emojis/glyphs': 'Check for PNG/JPEG or 1–2 grapheme '
                                                     'emojis/glyphs',
 'Check for Service Worker/Worker usage': 'Check for Service Worker/Worker usage',
 'Check the --name value.': 'Check the --name value.',
 'Check the --preview-port value.': 'Check the --preview-port value.',
 'Check the --version-name value.': 'Check the --version-name value.',
 'Check the 15 paths in template/manifest.json': 'Check the 15 paths in template/manifest.json',
 'Check the 18-character package rule.': 'Check the 18-character package rule.',
 'Check the APK signing step and file integrity.': 'Check the APK signing step and file integrity.',
 'Check the AXML patch results and aapt2 dump badging.': 'Check the AXML patch results and aapt2 '
                                                         'dump badging.',
 'Check the AXML value patch results': 'Check the AXML value patch results',
 'Check the Android SDK tools and Java runtime environment.': 'Check the Android SDK tools and '
                                                              'Java runtime environment.',
 'Check the C2A_HOME/keys permission.': 'Check the C2A_HOME/keys permission.',
 'Check the HTML patch.': 'Check the HTML patch.',
 'Check the HTML text file': 'Check the HTML text file',
 'Check the P1-4 contract (alias=c2a, minSdk=24).': 'Check the P1-4 contract (alias=c2a, '
                                                    'minSdk=24).',
 'Check the PKCS12 key and signing-tool errors.': 'Check the PKCS12 key and signing-tool errors.',
 'Check the ZIP writer output path.': 'Check the ZIP writer output path.',
 'Check the aligned unsigned APK path.': 'Check the aligned unsigned APK path.',
 'Check the apksigner output and C2A_HOME/state.': 'Check the apksigner output and C2A_HOME/state.',
 'Check the binary AndroidManifest.xml.': 'Check the binary AndroidManifest.xml.',
 'Check the binary manifest and resource table.': 'Check the binary manifest and resource table.',
 'Check the build environment and templates': 'Check the build environment and templates',
 'Check the build pipeline result.': 'Check the build pipeline result.',
 'Check the c2a signing-key generation step.': 'Check the c2a signing-key generation step.',
 'Check the file permissions of C2A_HOME.': 'Check the file permissions of C2A_HOME.',
 'Check the input and C2A_HOME permissions.': 'Check the input and C2A_HOME permissions.',
 'Check the key generation in the status file.': 'Check the key generation in the status file.',
 'Check the option values.': 'Check the option values.',
 'Check the package and version attributes in the APK manifest.': 'Check the package and version '
                                                                  'attributes in the APK manifest.',
 'Check the pasted HTML.': 'Check the pasted HTML.',
 'Check the path and filename': 'Check the path and filename',
 'Check the path for Android Build Tools 36.0.0': 'Check the path for Android Build Tools 36.0.0',
 'Check the permissions of the $C2A_HOME/keys directory and the installation of cryptography.': 'Check '
                                                                                                'the '
                                                                                                'permissions '
                                                                                                'of '
                                                                                                'the '
                                                                                                '$C2A_HOME/keys '
                                                                                                'directory '
                                                                                                'and '
                                                                                                'the '
                                                                                                'installation '
                                                                                                'of '
                                                                                                'cryptography.',
 'Check the signed output path.': 'Check the signed output path.',
 'Check the state file': 'Check the state file',
 'Check the supported encoding names': 'Check the supported encoding names',
 'Check the template APK again.': 'Check the template APK again.',
 'Check the template APK and ZIP entry layout.': 'Check the template APK and ZIP entry layout.',
 'Check the template path and icon mapping.': 'Check the template path and icon mapping.',
 'Check the template resource table.': 'Check the template resource table.',
 'Check the tool path or run c2a setup.': 'Check the tool path or run c2a setup.',
 'Check the unzipped executable file and the Java version.': 'Check the unzipped executable file '
                                                             'and the Java version.',
 'Check the values in the options panel.': 'Check the values in the options panel.',
 'Check the versionCode and the out directory.': 'Check the versionCode and the out directory.',
 'Check the zipalign/ZIP replacement steps': 'Check the zipalign/ZIP replacement steps',
 'Check your network connection and try again.': 'Check your network connection and try again.',
 'Checking backup settings…': 'Checking backup settings…',
 'Checking network settings…': 'Checking network settings…',
 'Checking the build tool installation status.': 'Checking the build tool installation status.',
 'Checking the official installation files.': 'Checking the official installation files.',
 'Choose HTML file': 'Choose HTML file',
 'Choose an HTML file.': 'Choose an HTML file.',
 'Choose another PNG/JPEG file.': 'Choose another PNG/JPEG file.',
 'Choose icon file': 'Choose icon file',
 'Choose only one icon input: a file, emoji, or glyph.': 'Choose only one icon input: a file, '
                                                         'emoji, or glyph.',
 'Choose or drop an HTML file': 'Choose or drop an HTML file',
 'Choose project folder': 'Choose project folder',
 'Choose project ZIP': 'Choose project ZIP',
 'Circle/Squarecl/Squiggle Preview PNG Path': 'Circle/Squarecl/Squiggle Preview PNG Path',
 'Compare the key store with the package-specific status file.': 'Compare the key store with the '
                                                                 'package-specific status file.',
 'Complete the key rotation again or recover the key vault.': 'Complete the key rotation again or '
                                                              'recover the key vault.',
 'Complete · APK is ready to download': 'Complete · APK is ready to download',
 'Confirm execution': 'Confirm execution',
 'Connect the computer and phone to the same Wi‑Fi. Enter one of the addresses below in Chrome on the phone to download the APK.': 'Connect '
                                                                                                                                   'the '
                                                                                                                                   'computer '
                                                                                                                                   'and '
                                                                                                                                   'phone '
                                                                                                                                   'to '
                                                                                                                                   'the '
                                                                                                                                   'same '
                                                                                                                                   'Wi‑Fi. '
                                                                                                                                   'Enter '
                                                                                                                                   'one '
                                                                                                                                   'of '
                                                                                                                                   'the '
                                                                                                                                   'addresses '
                                                                                                                                   'below '
                                                                                                                                   'in '
                                                                                                                                   'Chrome '
                                                                                                                                   'on '
                                                                                                                                   'the '
                                                                                                                                   'phone '
                                                                                                                                   'to '
                                                                                                                                   'download '
                                                                                                                                   'the '
                                                                                                                                   'APK.',
 "Connect the phone and computer to the same Wi‑Fi, then open one of the addresses below in the phone's browser.": 'Connect '
                                                                                                                   'the '
                                                                                                                   'phone '
                                                                                                                   'and '
                                                                                                                   'computer '
                                                                                                                   'to '
                                                                                                                   'the '
                                                                                                                   'same '
                                                                                                                   'Wi‑Fi, '
                                                                                                                   'then '
                                                                                                                   'open '
                                                                                                                   'one '
                                                                                                                   'of '
                                                                                                                   'the '
                                                                                                                   'addresses '
                                                                                                                   'below '
                                                                                                                   'in '
                                                                                                                   'the '
                                                                                                                   "phone's "
                                                                                                                   'browser.',
 'Connected to c2a serve.': 'Connected to c2a serve.',
 'Contain': 'Contain',
 'Conversion completed.': 'Conversion completed.',
 'Converting': 'Converting',
 'Copy address': 'Copy address',
 'Copy command': 'Copy command',
 'Could not check the backup setting.': 'Could not check the backup setting.',
 'Could not check the package or signing fingerprint.': 'Could not check the package or signing '
                                                        'fingerprint.',
 'Could not check tool status.': 'Could not check tool status.',
 'Could not find package/version in the aapt2 dump badging output.': 'Could not find '
                                                                     'package/version in the aapt2 '
                                                                     'dump badging output.',
 'Could not load APK permission information.': 'Could not load APK permission information.',
 'Could not load connection instructions.': 'Could not load connection instructions.',
 'Could not read APK metadata. Check Android SDK Build Tools and the template APK.': 'Could not '
                                                                                     'read APK '
                                                                                     'metadata. '
                                                                                     'Check '
                                                                                     'Android SDK '
                                                                                     'Build Tools '
                                                                                     'and the '
                                                                                     'template '
                                                                                     'APK.',
 'Could not read the HTML file.': 'Could not read the HTML file.',
 'Could not read the template manifest contract: ': 'Could not read the template manifest '
                                                    'contract: ',
 'Could not refresh the preview.': 'Could not refresh the preview.',
 'Could not resolve the existing import map for React ESM.': 'Could not resolve the existing '
                                                             'import map for React ESM.',
 'Could not resolve the import map.': 'Could not resolve the import map.',
 'Could not start installation.': 'Could not start installation.',
 'Data-descriptor/encrypted ZIP entries are not supported.': 'Data-descriptor/encrypted ZIP '
                                                             'entries are not supported.',
 'Default': 'Default',
 'Device preset': 'Device preset',
 'Different from package=': 'Different from package=',
 'Downgrade relative file references to warnings': 'Downgrade relative file references to warnings',
 'Download APK · retry with a new download if interrupted': 'Download APK · retry with a new '
                                                            'download if interrupted',
 'Drop an HTML file here': 'Drop an HTML file here',
 'Drop file': 'Drop file',
 'E0703: HTML input exceeds 30 MB.': 'E0703: HTML input exceeds 30 MB.',
 'Emoji font not found (NotoColorEmoji.ttf).': 'Emoji font not found (NotoColorEmoji.ttf).',
 'Enter the complete HTML from the Canvas Code view': 'Enter the complete HTML from the Canvas '
                                                      'Code view',
 'Entering…': 'Entering…',
 'Example: A': 'Example: A',
 'Executable file verified (the -h option is not supported in this version of Build Tools)': 'Executable '
                                                                                             'file '
                                                                                             'verified '
                                                                                             '(the '
                                                                                             '-h '
                                                                                             'option '
                                                                                             'is '
                                                                                             'not '
                                                                                             'supported '
                                                                                             'in '
                                                                                             'this '
                                                                                             'version '
                                                                                             'of '
                                                                                             'Build '
                                                                                             'Tools)',
 'Existing app ': 'Existing app ',
 'Export analysis report as JSON': 'Export analysis report as JSON',
 'External host: ': 'External host: ',
 'Extract the official Android tools and Java to a temporary folder.': 'Extract the official '
                                                                       'Android tools and Java to '
                                                                       'a temporary folder.',
 'Extraction was stopped to protect the installation files.': 'Extraction was stopped to protect '
                                                              'the installation files.',
 'Failed': 'Failed',
 'Failed to connect to the official download: ': 'Failed to connect to the official download: ',
 'Failed to generate or save the PKCS#12 signing key: ': 'Failed to generate or save the PKCS#12 '
                                                         'signing key: ',
 'Failed to install managed build tool: ': 'Failed to install managed build tool: ',
 'Failed to launch the tool to be installed: ': 'Failed to launch the tool to be installed: ',
 'Failed to move the old version status file to the package-specific file: ': 'Failed to move the '
                                                                              'old version status '
                                                                              'file to the '
                                                                              'package-specific '
                                                                              'file: ',
 'Failed to re-verify PKCS#12 file permissions: ': 'Failed to re-verify PKCS#12 file permissions: ',
 'Failed to read JRE archive file: ': 'Failed to read JRE archive file: ',
 'Failed to read master.key: ': 'Failed to read master.key: ',
 'Failed to read or verify the PKCS#12 certificate: ': 'Failed to read or verify the PKCS#12 '
                                                       'certificate: ',
 'Failed to read the allowBackup value of the final APK.': 'Failed to read the allowBackup value '
                                                           'of the final APK.',
 'Failed to restrict PKCS#12 file permissions: ': 'Failed to restrict PKCS#12 file permissions: ',
 'Failed to restrict master.key permissions': 'Failed to restrict master.key permissions',
 'Failed to start the worker: {exc}': 'Failed to start the worker: {exc}',
 'Failed to validate the final APK manifest value': 'Failed to validate the final APK manifest '
                                                    'value',
 'Failed to verify aapt2 execution: ': 'Failed to verify aapt2 execution: ',
 'Failed to verify the JRE version to be installed: ': 'Failed to verify the JRE version to be '
                                                       'installed: ',
 'Failed to verify the execution of apksigner.jar: ': 'Failed to verify the execution of '
                                                      'apksigner.jar: ',
 'Fell back to the original JSX and Babel runtime for the entire document.': 'Fell back to the '
                                                                             'original JSX and '
                                                                             'Babel runtime for '
                                                                             'the entire document.',
 'Fix the JSX or install esbuild.': 'Fix the JSX or install esbuild.',
 'Fix the JSX syntax or use --jsx runtime.': 'Fix the JSX syntax or use --jsx runtime.',
 'Fix the import map JSON.': 'Fix the import map JSON.',
 'Fix the import map.': 'Fix the import map.',
 'Fixed-width candidate: ': 'Fixed-width candidate: ',
 'Font Manager': 'Font Manager',
 'Font not found: DejaVuSans-Bold.ttf.': 'Font not found: DejaVuSans-Bold.ttf.',
 'Full bleed': 'Full bleed',
 'Generate 15 adaptive and legacy icons': 'Generate 15 adaptive and legacy icons',
 'Generate only patch and analysis reports': 'Generate only patch and analysis reports',
 'Generated 10 adaptive and 5 legacy icons': 'Generated 10 adaptive and 5 legacy icons',
 'Get the APK on a phone': 'Get the APK on a phone',
 'Glyph Foreground Color #RRGGBB': 'Glyph Foreground Color #RRGGBB',
 'HTML patch complete; JSX=': 'HTML patch complete; JSX=',
 'Icon': 'Icon',
 'Icon emoji': 'Icon emoji',
 'Icon fit': 'Icon fit',
 'Icon input or options are invalid: ': 'Icon input or options are invalid: ',
 'Icon/Theme Background Color #RRGGBB': 'Icon/Theme Background Color #RRGGBB',
 'If you want a new package, use --fresh-package.': 'If you want a new package, use '
                                                    '--fresh-package.',
 'Immersive': 'Immersive',
 'Include external files in the HTML or use --allow-multifile': 'Include external files in the '
                                                                'HTML or use --allow-multifile',
 'Included for compatibility with older Android devices.': 'Included for compatibility with older '
                                                           'Android devices.',
 'Input character encoding (e.g., utf-8, cp949)': 'Input character encoding (e.g., utf-8, cp949)',
 'Input exceeds 30 MB (': 'Input exceeds 30 MB (',
 'Input file not found: ': 'Input file not found: ',
 'Input is empty': 'Input is empty',
 'Input method': 'Input method',
 'Input title': 'Input title',
 'Input: ': 'Input: ',
 'Install Java 17 or later, or run c2a setup.': 'Install Java 17 or later, or run c2a setup.',
 'Install Location ': 'Install Location ',
 'Install build tools automatically': 'Install build tools automatically',
 'Install esbuild or use --jsx runtime.': 'Install esbuild or use --jsx runtime.',
 'Install from a computer (for developers)': 'Install from a computer (for developers)',
 'Installation complete': 'Installation complete',
 'Installation failed': 'Installation failed',
 'Installed': 'Installed',
 'Installing…': 'Installing…',
 'Invalid Modified UTF-8 bytes.': 'Invalid Modified UTF-8 bytes.',
 'Invalid package identifier: ': 'Invalid package identifier: ',
 'It is currently available only on this computer. To open it on a phone, check the network settings in Technical details.': 'It '
                                                                                                                             'is '
                                                                                                                             'currently '
                                                                                                                             'available '
                                                                                                                             'only '
                                                                                                                             'on '
                                                                                                                             'this '
                                                                                                                             'computer. '
                                                                                                                             'To '
                                                                                                                             'open '
                                                                                                                             'it '
                                                                                                                             'on '
                                                                                                                             'a '
                                                                                                                             'phone, '
                                                                                                                             'check '
                                                                                                                             'the '
                                                                                                                             'network '
                                                                                                                             'settings '
                                                                                                                             'in '
                                                                                                                             'Technical '
                                                                                                                             'details.',
 'Item': 'Item',
 'JRE archive hard link target not found: ': 'JRE archive hard link target not found: ',
 'JSX handling': 'JSX handling',
 'JSX transformation is disabled; keeping the runtime transformation setting.': 'JSX '
                                                                                'transformation is '
                                                                                'disabled; keeping '
                                                                                'the runtime '
                                                                                'transformation '
                                                                                'setting.',
 'JSX will be transformed by the Babel runtime.': 'JSX will be transformed by the Babel runtime.',
 'Java executable file not found': 'Java executable file not found',
 'Java executable not found.': 'Java executable not found.',
 'Java not installed': 'Java not installed',
 'Job {jobId} started': 'Job {jobId} started',
 'Key generation must be an integer greater than or equal to 0.': 'Key generation must be an '
                                                                  'integer greater than or equal '
                                                                  'to 0.',
 'Korean': 'Korean',
 'LICENSE ': 'LICENSE ',
 'Landscape': 'Landscape',
 'Launch the local Web UI': 'Launch the local Web UI',
 'List the statuses of saved packages': 'List the statuses of saved packages',
 'Loading guide data…': 'Loading guide data…',
 'Loading preview…': 'Loading preview…',
 'Lock': 'Lock',
 "Make sure it's an official Build Tools archive that's compatible with your host.": 'Make sure '
                                                                                     "it's an "
                                                                                     'official '
                                                                                     'Build Tools '
                                                                                     'archive '
                                                                                     "that's "
                                                                                     'compatible '
                                                                                     'with your '
                                                                                     'host.',
 'Manage the status and keys for each package': 'Manage the status and keys for each package',
 'Manifest Value & Splash Color Patch': 'Manifest Value & Splash Color Patch',
 'Manually specify an 18-character package name': 'Manually specify an 18-character package name',
 'Map it explicitly in the import map.': 'Map it explicitly in the import map.',
 'May be needed only to save internet downloads on Android 9 and earlier devices.': 'May be needed '
                                                                                    'only to save '
                                                                                    'internet '
                                                                                    'downloads on '
                                                                                    'Android 9 and '
                                                                                    'earlier '
                                                                                    'devices.',
 'Missing ': 'Missing ',
 'Missing <html> or <body> tag': 'Missing <html> or <body> tag',
 'Modify the template if the attribute must be added.': 'Modify the template if the attribute must '
                                                        'be added.',
 'Moved the existing import map before the first type=module script.': 'Moved the existing import '
                                                                       'map before the first '
                                                                       'type=module script.',
 'Multi-disk ZIPs are not supported.': 'Multi-disk ZIPs are not supported.',
 'Name for Package Guidance': 'Name for Package Guidance',
 'Name of this app ': 'Name of this app ',
 'No <head> was present; one was synthesized automatically.': 'No <head> was present; one was '
                                                              'synthesized automatically.',
 'No APK artifact was produced.': 'No APK artifact was produced.',
 'No certificate in PKCS#12': 'No certificate in PKCS#12',
 'No executable file in Temurin JRE: bin/': 'No executable file in Temurin JRE: bin/',
 'No schema or contract key in manifest.json': 'No schema or contract key in manifest.json',
 'No supported strike is available.': 'No supported strike is available.',
 'No template APK available': 'No template APK available',
 'No web dependencies': 'No web dependencies',
 'None': 'None',
 'None available': 'None available',
 'Not a JSON object: ': 'Not a JSON object: ',
 'Off': 'Off',
 'Official Archive ': 'Official Archive ',
 'Offline hosts': 'Offline hosts',
 'On a device with USB debugging enabled, you can use Android SDK Platform-Tools.': 'On a device '
                                                                                    'with USB '
                                                                                    'debugging '
                                                                                    'enabled, you '
                                                                                    'can use '
                                                                                    'Android SDK '
                                                                                    'Platform-Tools.',
 'On the phone, open one of the addresses shown above and download the APK file.': 'On the phone, '
                                                                                   'open one of '
                                                                                   'the addresses '
                                                                                   'shown above '
                                                                                   'and download '
                                                                                   'the APK file.',
 'Only the official Temurin JRE version 17 or higher can be installed.': 'Only the official '
                                                                         'Temurin JRE version 17 '
                                                                         'or higher can be '
                                                                         'installed.',
 'Open the UI in your browser': 'Open the UI in your browser',
 'Open the authenticated address to see phone connection instructions and the APK guide.': 'Open '
                                                                                           'the '
                                                                                           'authenticated '
                                                                                           'address '
                                                                                           'to see '
                                                                                           'phone '
                                                                                           'connection '
                                                                                           'instructions '
                                                                                           'and '
                                                                                           'the '
                                                                                           'APK '
                                                                                           'guide.',
 'Options must be a JSON object.': 'Options must be a JSON object.',
 'Or PNG/JPEG': 'Or PNG/JPEG',
 'Or letter': 'Or letter',
 'Orientation': 'Orientation',
 'Original APK permission declaration': 'Original APK permission declaration',
 'Output as NDJSON event': 'Output as NDJSON event',
 'Overlapping HTML patch edits.': 'Overlapping HTML patch edits.',
 'Overwrite with': 'Overwrite with',
 'P1-4 requires v2 and v3 signatures.': 'P1-4 requires v2 and v3 signatures.',
 'P1-5 permits only apksigner path C': 'P1-5 permits only apksigner path C',
 'PKCS#12 does not have a P-256 private key': 'PKCS#12 does not have a P-256 private key',
 'PNG/JPEG Launcher Icon Path': 'PNG/JPEG Launcher Icon Path',
 'Package': 'Package',
 'Package name to continue ': 'Package name to continue ',
 'Package {package}': 'Package {package}',
 'Padded approximation': 'Padded approximation',
 'Parse HTML input': 'Parse HTML input',
 'Passed apksigner verify, aapt2 badging, manifest, and alignment verification': 'Passed apksigner '
                                                                                 'verify, aapt2 '
                                                                                 'badging, '
                                                                                 'manifest, and '
                                                                                 'alignment '
                                                                                 'verification',
 'Paste': 'Paste',
 'Paste HTML copied from the Canvas Code view': 'Paste HTML copied from the Canvas Code view',
 'Paste the complete HTML source, not a file path. Up to 30 MB.': 'Paste the complete HTML source, '
                                                                  'not a file path. Up to 30 MB.',
 'Patch the HTML and generate a signed APK.': 'Patch the HTML and generate a signed APK.',
 'Plain HTTP external resource: ': 'Plain HTTP external resource: ',
 'Please check the downloaded file again.': 'Please check the downloaded file again.',
 'Please enter: ': 'Please enter: ',
 'Portrait': 'Portrait',
 'Prepare APK build tools': 'Prepare APK build tools',
 'Prepare the official Android build tools and Java 17': 'Prepare the official Android build tools '
                                                         'and Java 17',
 'Prepare the official tool for .': 'Prepare the official tool for .',
 'Preparing for installation…': 'Preparing for installation…',
 'Preserve the state file and restore it manually.': 'Preserve the state file and restore it '
                                                     'manually.',
 'Preserve your existing job and rerun it with a different build ID.': 'Preserve your existing job '
                                                                       'and rerun it with a '
                                                                       'different build ID.',
 'Preview Device preset': 'Preview Device preset',
 'Preview server response error': 'Preview server response error',
 'Print the version': 'Print the version',
 'Processed locally · authentication uses an HttpOnly session cookie': 'Processed locally · '
                                                                       'authentication uses an '
                                                                       'HttpOnly session cookie',
 'Progress': 'Progress',
 'Promote warning to error': 'Promote warning to error',
 'Prompt for a new app package': 'Prompt for a new app package',
 'Python 3.11 or later is required.': 'Python 3.11 or later is required.',
 'Re-bake the unsigned template': 'Re-bake the unsigned template',
 'Re-bake with python tools/bake_template.py': 'Re-bake with python tools/bake_template.py',
 'React 19 or a React 19-specific API was detected': 'React 19 or a React 19-specific API was '
                                                     'detected',
 'React Global: ': 'React Global: ',
 'React globals are used, but runtime injection is disabled.': 'React globals are used, but '
                                                               'runtime injection is disabled.',
 'Ready': 'Ready',
 'Recheck the official Build Tools archive': 'Recheck the official Build Tools archive',
 'Reduce the HTML input to 30 MB or less': 'Reduce the HTML input to 30 MB or less',
 'Reduce the HTML input to 30 MB or less.': 'Reduce the HTML input to 30 MB or less.',
 'Reduce the HTML to 30MB or less.': 'Reduce the HTML to 30MB or less.',
 'Reduce the icon file size.': 'Reduce the icon file size.',
 'Reduce the input and build again at 20MB or less.': 'Reduce the input and build again at 20MB or '
                                                      'less.',
 'Reduce the input blocks or use --jsx runtime.': 'Reduce the input blocks or use --jsx runtime.',
 'Refreshing preview…': 'Refreshing preview…',
 'Reinstall managed tools even if system tools are available': 'Reinstall managed tools even if '
                                                               'system tools are available',
 'Relative-path external file reference ': 'Relative-path external file reference ',
 'Relative-path external file reference: ': 'Relative-path external file reference: ',
 'Remove the status file for this package': 'Remove the status file for this package',
 'Removed': 'Removed',
 'Replace ZIP entry; resources.arsc=STORED': 'Replace ZIP entry; resources.arsc=STORED',
 'Replace and install the verified tools in C2A_HOME/tools.': 'Replace and install the verified '
                                                              'tools in C2A_HOME/tools.',
 'Replace only the manifest, web assets, 15 launcher PNGs, and patched resources.arsc.': 'Replace '
                                                                                         'only the '
                                                                                         'manifest, '
                                                                                         'web '
                                                                                         'assets, '
                                                                                         '15 '
                                                                                         'launcher '
                                                                                         'PNGs, '
                                                                                         'and '
                                                                                         'patched '
                                                                                         'resources.arsc.',
 'Replace the signing certificate for . Existing installations cannot be updated.': 'Replace the '
                                                                                    'signing '
                                                                                    'certificate '
                                                                                    'for . '
                                                                                    'Existing '
                                                                                    'installations '
                                                                                    'cannot be '
                                                                                    'updated.',
 'Request error': 'Request error',
 'Request failed': 'Request failed',
 'Request received.': 'Request received.',
 'Requesting': 'Requesting',
 'Required items: {missing}': 'Required items: {missing}',
 'ResTable_entry exceeds the type chunk.': 'ResTable_entry exceeds the type chunk.',
 'Res_value exceeds the type chunk.': 'Res_value exceeds the type chunk.',
 'Reset Status': 'Reset Status',
 'Resolve': 'Resolve',
 'Restart c2a serve.': 'Restart c2a serve.',
 'Restore the bundled fonts or run c2a doctor --fonts.': 'Restore the bundled fonts or run c2a '
                                                         'doctor --fonts.',
 'Restore the bundled fonts.': 'Restore the bundled fonts.',
 'Restore the key file from a secure backup': 'Restore the key file from a secure backup',
 'Result': 'Result',
 'Review the host platform and official tool architecture': 'Review the host platform and official '
                                                            'tool architecture',
 'Rotate the persistent signing key for this package': 'Rotate the persistent signing key for this '
                                                       'package',
 'Rotate to landscape': 'Rotate to landscape',
 'Rotate to portrait': 'Rotate to portrait',
 'Run c2a doctor --fonts.': 'Run c2a doctor --fonts.',
 "Run pip install 'c2a[web]'": "Run pip install 'c2a[web]'",
 'Runtime': 'Runtime',
 'SHA-256 mismatch: manifest=': 'SHA-256 mismatch: manifest=',
 'Safe area': 'Safe area',
 'Select a PNG or JPEG file.': 'Select a PNG or JPEG file.',
 'Select a single .html/.htm file or paste the complete HTML.': 'Select a single .html/.htm file '
                                                                'or paste the complete HTML.',
 'Select an .html or .htm file.': 'Select an .html or .htm file.',
 'Selection tools ': 'Selection tools ',
 'Set C2A_HOME to a directory outside the repository.': 'Set C2A_HOME to a directory outside the '
                                                        'repository.',
 'Show font installation status in detail': 'Show font installation status in detail',
 'Sign the unsigned APK to a separate output file.': 'Sign the unsigned APK to a separate output '
                                                     'file.',
 'Signing Key Rotation': 'Signing Key Rotation',
 'Signing SHA-256 {fingerprint}': 'Signing SHA-256 {fingerprint}',
 'Single HTML file to analyze': 'Single HTML file to analyze',
 'Single HTML file to build': 'Single HTML file to build',
 'Skip confirmation to overwrite in Strict Mode': 'Skip confirmation to overwrite in Strict Mode',
 'Skip warning confirmation twice': 'Skip warning confirmation twice',
 'Specified encoding ': 'Specified encoding ',
 'Specified package slug ': 'Specified package slug ',
 'Specify --fresh-package': 'Specify --fresh-package',
 'Specify --yes to confirm updating the existing app': 'Specify --yes to confirm updating the '
                                                       'existing app',
 'Specify a larger integer for --version-code.': 'Specify a larger integer for --version-code.',
 'Specify a package yourself or generate a new one.': 'Specify a package yourself or generate a '
                                                      'new one.',
 'Specify a value from 1 to 2147483647': 'Specify a value from 1 to 2147483647',
 'Specify a value other than 8788 for the UI port.': 'Specify a value other than 8788 for the UI '
                                                     'port.',
 'Specify an HTML file': 'Specify an HTML file',
 'Specify html and name.': 'Specify html and name.',
 'Specify only P1 build options.': 'Specify only P1 build options.',
 'Specify only one of an icon file, emoji, or glyph.': 'Specify only one of an icon file, emoji, '
                                                       'or glyph.',
 'Specify only one of icon, emoji, or glyph.': 'Specify only one of icon, emoji, or glyph.',
 'Specify the 4hex value for --package-salt.': 'Specify the 4hex value for --package-salt.',
 'Specify the source character encoding with --encoding': 'Specify the source character encoding '
                                                          'with --encoding',
 'Supported platforms are Windows x64, Linux x64, and macOS x64/arm64.': 'Supported platforms are '
                                                                         'Windows x64, Linux x64, '
                                                                         'and macOS x64/arm64.',
 'Switch to landscape mode': 'Switch to landscape mode',
 'Technical details': 'Technical details',
 'Template manifest.json is missing': 'Template manifest.json is missing',
 'Temurin JRE 17 asset not found: ': 'Temurin JRE 17 asset not found: ',
 'Text selection': 'Text selection',
 'The APK build tools are not ready. Click the automatic installation button at the top.': 'The '
                                                                                           'APK '
                                                                                           'build '
                                                                                           'tools '
                                                                                           'are '
                                                                                           'not '
                                                                                           'ready. '
                                                                                           'Click '
                                                                                           'the '
                                                                                           'automatic '
                                                                                           'installation '
                                                                                           'button '
                                                                                           'at the '
                                                                                           'top.',
 'The Adoptium JRE metadata JSON is invalid.': 'The Adoptium JRE metadata JSON is invalid.',
 'The Android tool command is empty.': 'The Android tool command is empty.',
 'The Babel CDN runtime is required.': 'The Babel CDN runtime is required.',
 'The Google Build Tools archive is missing required files: ': 'The Google Build Tools archive is '
                                                               'missing required files: ',
 'The HTML exceeds 30MB.': 'The HTML exceeds 30MB.',
 'The HTML input exceeds 30MB.': 'The HTML input exceeds 30MB.',
 'The JRE archive symbolic link points outside the installation folder: ': 'The JRE archive '
                                                                           'symbolic link points '
                                                                           'outside the '
                                                                           'installation folder: ',
 'The JSON request must be an object.': 'The JSON request must be an object.',
 'The JSX runtime is required.': 'The JSX runtime is required.',
 'The PKCS#12 key generation differs from the state: ': 'The PKCS#12 key generation differs from '
                                                        'the state: ',
 'The PKCS#12 private key and the certificate public key do not match.': 'The PKCS#12 private key '
                                                                         'and the certificate '
                                                                         'public key do not match.',
 'The RES_TABLE_TYPE header or total size is invalid.': 'The RES_TABLE_TYPE header or total size '
                                                        'is invalid.',
 'The React runtime is required.': 'The React runtime is required.',
 'The ResTable_entry size is invalid.': 'The ResTable_entry size is invalid.',
 'The Res_value size is less than 8.': 'The Res_value size is less than 8.',
 'The SHA-256 or size of the template APK differs from that of manifest.json.': 'The SHA-256 or '
                                                                                'size of the '
                                                                                'template APK '
                                                                                'differs from that '
                                                                                'of manifest.json.',
 'The START_ELEMENT header is truncated.': 'The START_ELEMENT header is truncated.',
 'The UI and the preview must use different ports.': 'The UI and the preview must use different '
                                                     'ports.',
 'The UTF-16 length field is truncated.': 'The UTF-16 length field is truncated.',
 'The UTF-16 length of the UTF-8 string does not match.': 'The UTF-16 length of the UTF-8 string '
                                                          'does not match.',
 'The UTF-16 string has no terminator word.': 'The UTF-16 string has no terminator word.',
 'The UTF-16 string length is out of range.': 'The UTF-16 string length is out of range.',
 'The UTF-8 length field is truncated.': 'The UTF-8 length field is truncated.',
 'The UTF-8 string has no terminator byte.': 'The UTF-8 string has no terminator byte.',
 'The UTF-8 string length is out of range.': 'The UTF-8 string length is out of range.',
 'The ZIP EOCD length or archive comment is invalid.': 'The ZIP EOCD length or archive comment is '
                                                       'invalid.',
 'The ZIP EOCD record is missing.': 'The ZIP EOCD record is missing.',
 'The ZIP extra field data is truncated.': 'The ZIP extra field data is truncated.',
 'The ZIP extra field header is truncated.': 'The ZIP extra field header is truncated.',
 'The ZIP extra field is too large.': 'The ZIP extra field is too large.',
 'The app name must be 1–40 characters without line breaks.': 'The app name must be 1–40 '
                                                              'characters without line breaks.',
 'The archive path points outside the installation folder: ': 'The archive path points outside the '
                                                              'installation folder: ',
 'The archive symbolic link points outside the installation folder: ': 'The archive symbolic link '
                                                                       'points outside the '
                                                                       'installation folder: ',
 'The attribute array exceeds the START_ELEMENT chunk boundary.': 'The attribute array exceeds the '
                                                                  'START_ELEMENT chunk boundary.',
 'The build tools are installed. You can now create an APK.': 'The build tools are installed. You '
                                                              'can now create an APK.',
 'The central directory extends beyond the EOCD.': 'The central directory extends beyond the EOCD.',
 'The central directory name/extra/comment is truncated.': 'The central directory '
                                                           'name/extra/comment is truncated.',
 'The central directory record is truncated.': 'The central directory record is truncated.',
 'The central directory signature is invalid.': 'The central directory signature is invalid.',
 'The central directory size differs from the entry total.': 'The central directory size differs '
                                                             'from the entry total.',
 'The certSha256 and PKCS#12 certificates of the state are different: ': 'The certSha256 and '
                                                                         'PKCS#12 certificates of '
                                                                         'the state are '
                                                                         'different: ',
 'The certSha256 value of the state is incorrect: ': 'The certSha256 value of the state is '
                                                     'incorrect: ',
 'The certificate CN does not match the package name.': 'The certificate CN does not match the '
                                                        'package name.',
 'The certificate public key is not P-256': 'The certificate public key is not P-256',
 'The certificate serial does not match the value calculated from the package name.': 'The '
                                                                                      'certificate '
                                                                                      'serial does '
                                                                                      'not match '
                                                                                      'the value '
                                                                                      'calculated '
                                                                                      'from the '
                                                                                      'package '
                                                                                      'name.',
 "The certificate's BasicConstraints do not match the ca=False contract.": "The certificate's "
                                                                           'BasicConstraints do '
                                                                           'not match the ca=False '
                                                                           'contract.',
 "The certificate's notAfter does not match the contract value.": "The certificate's notAfter does "
                                                                  'not match the contract value.',
 "The certificate's notBefore does not match the contract value.": "The certificate's notBefore "
                                                                   'does not match the contract '
                                                                   'value.',
 'The check for updates to existing apps has been canceled.': 'The check for updates to existing '
                                                              'apps has been canceled.',
 'The chunk end does not match the document length.': 'The chunk end does not match the document '
                                                      'length.',
 'The chunk header is truncated.': 'The chunk header is truncated.',
 'The download address is not an official source: ': 'The download address is not an official '
                                                     'source: ',
 'The download file is empty: ': 'The download file is empty: ',
 'The emoji must be 1–2 grapheme clusters.': 'The emoji must be 1–2 grapheme clusters.',
 'The existing installation cannot be updated. Recover the key or explicitly rotate it with c2a state --rotate-key.': 'The '
                                                                                                                      'existing '
                                                                                                                      'installation '
                                                                                                                      'cannot '
                                                                                                                      'be '
                                                                                                                      'updated. '
                                                                                                                      'Recover '
                                                                                                                      'the '
                                                                                                                      'key '
                                                                                                                      'or '
                                                                                                                      'explicitly '
                                                                                                                      'rotate '
                                                                                                                      'it '
                                                                                                                      'with '
                                                                                                                      'c2a '
                                                                                                                      'state '
                                                                                                                      '--rotate-key.',
 'The existing tool will be retained. Please run the c2a setup again.': 'The existing tool will be '
                                                                        'retained. Please run the '
                                                                        'c2a setup again.',
 'The existing versionCode value is incorrect: ': 'The existing versionCode value is incorrect: ',
 'The extended UTF-16 length field is truncated.': 'The extended UTF-16 length field is truncated.',
 'The file chunk type is not RES_XML_TYPE.': 'The file chunk type is not RES_XML_TYPE.',
 'The file header size differs from the actual length.': 'The file header size differs from the '
                                                         'actual length.',
 'The file is not a supported icon format.': 'The file is not a supported icon format.',
 'The file is not an HTML file.': 'The file is not an HTML file.',
 'The final APK is missing 15 icons.': 'The final APK is missing 15 icons.',
 'The final APK manifest has no boolean allowBackup value.': 'The final APK manifest has no '
                                                             'boolean allowBackup value.',
 'The final APK resources.arsc is not STORED.': 'The final APK resources.arsc is not STORED.',
 'The following are the original permissions and build information read from the APK. After the APK is built, they are replaced with the actual values for that build.': 'The '
                                                                                                                                                                         'following '
                                                                                                                                                                         'are '
                                                                                                                                                                         'the '
                                                                                                                                                                         'original '
                                                                                                                                                                         'permissions '
                                                                                                                                                                         'and '
                                                                                                                                                                         'build '
                                                                                                                                                                         'information '
                                                                                                                                                                         'read '
                                                                                                                                                                         'from '
                                                                                                                                                                         'the '
                                                                                                                                                                         'APK. '
                                                                                                                                                                         'After '
                                                                                                                                                                         'the '
                                                                                                                                                                         'APK '
                                                                                                                                                                         'is '
                                                                                                                                                                         'built, '
                                                                                                                                                                         'they '
                                                                                                                                                                         'are '
                                                                                                                                                                         'replaced '
                                                                                                                                                                         'with '
                                                                                                                                                                         'the '
                                                                                                                                                                         'actual '
                                                                                                                                                                         'values '
                                                                                                                                                                         'for '
                                                                                                                                                                         'that '
                                                                                                                                                                         'build.',
 'The font did not draw the emoji.': 'The font did not draw the emoji.',
 'The generated APK exceeds the size limit: ': 'The generated APK exceeds the size limit: ',
 'The global string pool is missing.': 'The global string pool is missing.',
 'The glyph must be 1–2 characters.': 'The glyph must be 1–2 characters.',
 'The icon file exceeds 8MB.': 'The icon file exceeds 8MB.',
 'The icon input exceeds 8MB.': 'The icon input exceeds 8MB.',
 'The icon resource path differs from the template contract: ': 'The icon resource path differs '
                                                                'from the template contract: ',
 'The image dimensions are empty.': 'The image dimensions are empty.',
 'The job exceeded 120 seconds, so the worker process was terminated.': 'The job exceeded 120 '
                                                                        'seconds, so the worker '
                                                                        'process was terminated.',
 'The job queue is full (maximum {self.max_jobs} jobs).': 'The job queue is full (maximum '
                                                          '{self.max_jobs} jobs).',
 'The job server is shutting down.': 'The job server is shutting down.',
 'The job was stopped because the server shut down.': 'The job was stopped because the server shut '
                                                      'down.',
 'The keyGeneration value of the state is incorrect: ': 'The keyGeneration value of the state is '
                                                        'incorrect: ',
 'The list of ZIP entries in the template APK differs from manifest.json.': 'The list of ZIP '
                                                                            'entries in the '
                                                                            'template APK differs '
                                                                            'from manifest.json.',
 'The manifest.json entries are incorrect.': 'The manifest.json entries are incorrect.',
 'The master key must be exactly 32 bytes.': 'The master key must be exactly 32 bytes.',
 'The master.key size is not 32 bytes.': 'The master.key size is not 32 bytes.',
 'The official Adoptium metadata response could not be verified.': 'The official Adoptium metadata '
                                                                   'response could not be '
                                                                   'verified.',
 'The only currently supported --refactor value is none': 'The only currently supported --refactor '
                                                          'value is none',
 'The options JSON is invalid.': 'The options JSON is invalid.',
 'The output APK exceeds 20MB: {apk_bytes} bytes': 'The output APK exceeds 20MB: {apk_bytes} bytes',
 'The package child-chunk boundary is invalid.': 'The package child-chunk boundary is invalid.',
 'The package child-chunk header is truncated.': 'The package child-chunk header is truncated.',
 'The package header is too short.': 'The package header is too short.',
 'The package must be app.c2a. + 10 characters ([a-z][a-z0-9]{9})': 'The package must be app.c2a. '
                                                                    '+ 10 characters '
                                                                    '([a-z][a-z0-9]{9})',
 'The package salt must be a 4-digit hexadecimal number.': 'The package salt must be a 4-digit '
                                                           'hexadecimal number.',
 'The package, version, and signing fingerprint will be shown after the APK is created.': 'The '
                                                                                          'package, '
                                                                                          'version, '
                                                                                          'and '
                                                                                          'signing '
                                                                                          'fingerprint '
                                                                                          'will be '
                                                                                          'shown '
                                                                                          'after '
                                                                                          'the APK '
                                                                                          'is '
                                                                                          'created.',
 'The package/versionCode/versionName of the APK after signing differs from the request.': 'The '
                                                                                           'package/versionCode/versionName '
                                                                                           'of the '
                                                                                           'APK '
                                                                                           'after '
                                                                                           'signing '
                                                                                           'differs '
                                                                                           'from '
                                                                                           'the '
                                                                                           'request.',
 'The port must be in the range of 1–65535.': 'The port must be in the range of 1–65535.',
 'The preview port must be 1–65535 or 0 (ephemeral port).': 'The preview port must be 1–65535 or 0 '
                                                            '(ephemeral port).',
 'The rendering result is empty.': 'The rendering result is empty.',
 'The request format is not supported.': 'The request format is not supported.',
 'The required tools are already available, so the download was skipped.': 'The required tools are '
                                                                           'already available, so '
                                                                           'the download was '
                                                                           'skipped.',
 'The resource table header size is invalid.': 'The resource table header size is invalid.',
 'The sha256 value in manifest.json is incorrect.': 'The sha256 value in manifest.json is '
                                                    'incorrect.',
 'The signed output must differ from the input APK.': 'The signed output must differ from the '
                                                      'input APK.',
 'The signing APK certificate SHA-256 differs from the one in the stored PKCS#12 certificate.': 'The '
                                                                                                'signing '
                                                                                                'APK '
                                                                                                'certificate '
                                                                                                'SHA-256 '
                                                                                                'differs '
                                                                                                'from '
                                                                                                'the '
                                                                                                'one '
                                                                                                'in '
                                                                                                'the '
                                                                                                'stored '
                                                                                                'PKCS#12 '
                                                                                                'certificate.',
 'The signing alias, password, or minSdk setting is invalid.': 'The signing alias, password, or '
                                                               'minSdk setting is invalid.',
 'The state value must be a JSON object.': 'The state value must be a JSON object.',
 'The stored certificate is missing: ': 'The stored certificate is missing: ',
 'The string length is truncated.': 'The string length is truncated.',
 'The string offset is outside the data area.': 'The string offset is outside the data area.',
 'The string-data boundary is invalid.': 'The string-data boundary is invalid.',
 'The string-pool chunk header is invalid.': 'The string-pool chunk header is invalid.',
 'The string-pool offset array is out of range.': 'The string-pool offset array is out of range.',
 'The string-pool size/header length is invalid.': 'The string-pool size/header length is invalid.',
 'The template APK contains an APK v2/v3 signature block.': 'The template APK contains an APK '
                                                            'v2/v3 signature block.',
 'The template entry contracts are different: ': 'The template entry contracts are different: ',
 'The template is missing a P1 required entry or 15 icon paths.': 'The template is missing a P1 '
                                                                  'required entry or 15 icon '
                                                                  'paths.',
 'The template resources.arsc is not STORED.': 'The template resources.arsc is not STORED.',
 'The top-level chunk does not match the file size.': 'The top-level chunk does not match the file '
                                                      'size.',
 'The top-level import map value must be an object.': 'The top-level import map value must be an '
                                                      'object.',
 'The total ZIP extra field length exceeds 65535 bytes.': 'The total ZIP extra field length '
                                                          'exceeds 65535 bytes.',
 'The transpilation output contains a closing </script> tag.': 'The transpilation output contains '
                                                               'a closing </script> tag.',
 'The type entry offset array exceeds the chunk boundary.': 'The type entry offset array exceeds '
                                                            'the chunk boundary.',
 'The type/key string-pool exceeds the package boundary.': 'The type/key string-pool exceeds the '
                                                           'package boundary.',
 'The type/key string-pool offset exceeds the package boundary.': 'The type/key string-pool offset '
                                                                  'exceeds the package boundary.',
 'The typedValue size is less than 8.': 'The typedValue size is less than 8.',
 'The versionCode is the previous value (': 'The versionCode is the previous value (',
 'The warning was promoted to an error in strict mode.': 'The warning was promoted to an error in '
                                                         'strict mode.',
 "The worker process exited unexpectedly (exit={result.get('exitcode')}).": 'The worker process '
                                                                            'exited unexpectedly '
                                                                            "(exit={result.get('exitcode')}).",
 'The working directory already exists: ': 'The working directory already exists: ',
 'There are no Android tool files to install: ': 'There are no Android tool files to install: ',
 'There are no official Temurin JRE 17 assets in the Adoptium metadata.': 'There are no official '
                                                                          'Temurin JRE 17 assets '
                                                                          'in the Adoptium '
                                                                          'metadata.',
 'There are not 15 icon resources: ': 'There are not 15 icon resources: ',
 'There are unauthorized permissions for  (exceeded=0x': 'There are unauthorized permissions for  '
                                                         '(exceeded=0x',
 'There is a drive path in the archive: ': 'There is a drive path in the archive: ',
 'There is an error-level warning.': 'There is an error-level warning.',
 'There is an unsafe path in the archive: ': 'There is an unsafe path in the archive: ',
 'There is no <head> for inserting the React ESM import.': 'There is no <head> for inserting the '
                                                           'React ESM import.',
 'There is no <head> for inserting the React runtime.': 'There is no <head> for inserting the '
                                                        'React runtime.',
 'There is no saved package status.': 'There is no saved package status.',
 'This app connects to the internet to display web pages. On Android 9 and earlier, it may request storage permission when saving files downloaded from the internet. File saving and sharing take place on screens provided by Android.': 'This '
                                                                                                                                                                                                                                           'app '
                                                                                                                                                                                                                                           'connects '
                                                                                                                                                                                                                                           'to '
                                                                                                                                                                                                                                           'the '
                                                                                                                                                                                                                                           'internet '
                                                                                                                                                                                                                                           'to '
                                                                                                                                                                                                                                           'display '
                                                                                                                                                                                                                                           'web '
                                                                                                                                                                                                                                           'pages. '
                                                                                                                                                                                                                                           'On '
                                                                                                                                                                                                                                           'Android '
                                                                                                                                                                                                                                           '9 '
                                                                                                                                                                                                                                           'and '
                                                                                                                                                                                                                                           'earlier, '
                                                                                                                                                                                                                                           'it '
                                                                                                                                                                                                                                           'may '
                                                                                                                                                                                                                                           'request '
                                                                                                                                                                                                                                           'storage '
                                                                                                                                                                                                                                           'permission '
                                                                                                                                                                                                                                           'when '
                                                                                                                                                                                                                                           'saving '
                                                                                                                                                                                                                                           'files '
                                                                                                                                                                                                                                           'downloaded '
                                                                                                                                                                                                                                           'from '
                                                                                                                                                                                                                                           'the '
                                                                                                                                                                                                                                           'internet. '
                                                                                                                                                                                                                                           'File '
                                                                                                                                                                                                                                           'saving '
                                                                                                                                                                                                                                           'and '
                                                                                                                                                                                                                                           'sharing '
                                                                                                                                                                                                                                           'take '
                                                                                                                                                                                                                                           'place '
                                                                                                                                                                                                                                           'on '
                                                                                                                                                                                                                                           'screens '
                                                                                                                                                                                                                                           'provided '
                                                                                                                                                                                                                                           'by '
                                                                                                                                                                                                                                           'Android.',
 'This command is not supported.': 'This command is not supported.',
 'This is a template with signature marks: ': 'This is a template with signature marks: ',
 "This is an illustrative diagram created for documentation. Turn on “Allow from this source” only for the app that opened the APK (for example, Chrome), and follow your device's instructions for the actual menu names.": 'This '
                                                                                                                                                                                                                             'is '
                                                                                                                                                                                                                             'an '
                                                                                                                                                                                                                             'illustrative '
                                                                                                                                                                                                                             'diagram '
                                                                                                                                                                                                                             'created '
                                                                                                                                                                                                                             'for '
                                                                                                                                                                                                                             'documentation. '
                                                                                                                                                                                                                             'Turn '
                                                                                                                                                                                                                             'on '
                                                                                                                                                                                                                             '“Allow '
                                                                                                                                                                                                                             'from '
                                                                                                                                                                                                                             'this '
                                                                                                                                                                                                                             'source” '
                                                                                                                                                                                                                             'only '
                                                                                                                                                                                                                             'for '
                                                                                                                                                                                                                             'the '
                                                                                                                                                                                                                             'app '
                                                                                                                                                                                                                             'that '
                                                                                                                                                                                                                             'opened '
                                                                                                                                                                                                                             'the '
                                                                                                                                                                                                                             'APK '
                                                                                                                                                                                                                             '(for '
                                                                                                                                                                                                                             'example, '
                                                                                                                                                                                                                             'Chrome), '
                                                                                                                                                                                                                             'and '
                                                                                                                                                                                                                             'follow '
                                                                                                                                                                                                                             'your '
                                                                                                                                                                                                                             "device's "
                                                                                                                                                                                                                             'instructions '
                                                                                                                                                                                                                             'for '
                                                                                                                                                                                                                             'the '
                                                                                                                                                                                                                             'actual '
                                                                                                                                                                                                                             'menu '
                                                                                                                                                                                                                             'names.',
 'This is an illustrative diagram created for documentation. Verify the source and APK, then choose whether to install it yourself. c2a does not disable warnings or automatically approve installation.': 'This '
                                                                                                                                                                                                           'is '
                                                                                                                                                                                                           'an '
                                                                                                                                                                                                           'illustrative '
                                                                                                                                                                                                           'diagram '
                                                                                                                                                                                                           'created '
                                                                                                                                                                                                           'for '
                                                                                                                                                                                                           'documentation. '
                                                                                                                                                                                                           'Verify '
                                                                                                                                                                                                           'the '
                                                                                                                                                                                                           'source '
                                                                                                                                                                                                           'and '
                                                                                                                                                                                                           'APK, '
                                                                                                                                                                                                           'then '
                                                                                                                                                                                                           'choose '
                                                                                                                                                                                                           'whether '
                                                                                                                                                                                                           'to '
                                                                                                                                                                                                           'install '
                                                                                                                                                                                                           'it '
                                                                                                                                                                                                           'yourself. '
                                                                                                                                                                                                           'c2a '
                                                                                                                                                                                                           'does '
                                                                                                                                                                                                           'not '
                                                                                                                                                                                                           'disable '
                                                                                                                                                                                                           'warnings '
                                                                                                                                                                                                           'or '
                                                                                                                                                                                                           'automatically '
                                                                                                                                                                                                           'approve '
                                                                                                                                                                                                           'installation.',
 'Title : ': 'Title : ',
 'To connect from another device, run c2a serve --host 0.0.0.0 --port {port} in a terminal.': 'To '
                                                                                              'connect '
                                                                                              'from '
                                                                                              'another '
                                                                                              'device, '
                                                                                              'run '
                                                                                              'c2a '
                                                                                              'serve '
                                                                                              '--host '
                                                                                              '0.0.0.0 '
                                                                                              '--port '
                                                                                              '{port} '
                                                                                              'in '
                                                                                              'a '
                                                                                              'terminal.',
 'Total JSX transformation time exceeded 15 seconds.': 'Total JSX transformation time exceeded 15 '
                                                       'seconds.',
 'Try again shortly.': 'Try again shortly.',
 'Unable to parse version: ': 'Unable to parse version: ',
 'Unmapped bare import: ': 'Unmapped bare import: ',
 'Unsupported JRE archive item: ': 'Unsupported JRE archive item: ',
 'Unsupported Temurin JRE compressed format: ': 'Unsupported Temurin JRE compressed format: ',
 'Unsupported installation architecture: ': 'Unsupported installation architecture: ',
 'Unsupported installation platform: ': 'Unsupported installation platform: ',
 "Unsupported options: {', '.join(sorted(unexpected))}": "Unsupported options: {', "
                                                         "'.join(sorted(unexpected))}",
 'Update (package=': 'Update (package=',
 'Update . To continue, enter the package name. ': 'Update . To continue, enter the package name. ',
 'Update to existing app: ': 'Update to existing app: ',
 'Use': 'Use',
 'Use --emoji or another --glyph instead.': 'Use --emoji or another --glyph instead.',
 'Use --engine c until P1-6 is complete': 'Use --engine c until P1-6 is complete',
 'Use --glyph instead.': 'Use --glyph instead.',
 'Use --react inject or --react esm.': 'Use --react inject or --react esm.',
 'Use --react-version 18.3.1.': 'Use --react-version 18.3.1.',
 'Use --refactor none': 'Use --refactor none',
 'Use a 32-bit integer of at least 1.': 'Use a 32-bit integer of at least 1.',
 'Use app.c2a. + 10 lowercase letters or digits (starting with a lowercase letter).': 'Use '
                                                                                      'app.c2a. + '
                                                                                      '10 '
                                                                                      'lowercase '
                                                                                      'letters or '
                                                                                      'digits '
                                                                                      '(starting '
                                                                                      'with a '
                                                                                      'lowercase '
                                                                                      'letter).',
 'Use c2a state --forget to clear the state or recover the key store.': 'Use c2a state --forget to '
                                                                        'clear the state or '
                                                                        'recover the key store.',
 'Use esbuild transformation or fix the JSX.': 'Use esbuild transformation or fix the JSX.',
 'Use portrait, landscape, or unspecified.': 'Use portrait, landscape, or unspecified.',
 'Use the #RRGGBB format': 'Use the #RRGGBB format',
 'Use true or false.': 'Use true or false.',
 'Used to load web pages and online resources.': 'Used to load web pages and online resources.',
 'Verify the certificate hash in the status file': 'Verify the certificate hash in the status file',
 'Version': 'Version',
 'Warning ': 'Warning ',
 'Warning (1/3): The 0.0.0.0 binding receives requests from all network interfaces.': 'Warning '
                                                                                      '(1/3): The '
                                                                                      '0.0.0.0 '
                                                                                      'binding '
                                                                                      'receives '
                                                                                      'requests '
                                                                                      'from all '
                                                                                      'network '
                                                                                      'interfaces.',
 'Warning (2/3): Other devices on the same Wi-Fi/LAN may also connect.': 'Warning (2/3): Other '
                                                                         'devices on the same '
                                                                         'Wi-Fi/LAN may also '
                                                                         'connect.',
 'Warning (3/3): Do not share the token URL, and shut down the server when you are done using it.': 'Warning '
                                                                                                    '(3/3): '
                                                                                                    'Do '
                                                                                                    'not '
                                                                                                    'share '
                                                                                                    'the '
                                                                                                    'token '
                                                                                                    'URL, '
                                                                                                    'and '
                                                                                                    'shut '
                                                                                                    'down '
                                                                                                    'the '
                                                                                                    'server '
                                                                                                    'when '
                                                                                                    'you '
                                                                                                    'are '
                                                                                                    'done '
                                                                                                    'using '
                                                                                                    'it.',
 'Warning: ': 'Warning: ',
 'Warning: with icacls ': 'Warning: with icacls ',
 'When installation finishes, tap Open to launch the app.': 'When installation finishes, tap Open '
                                                            'to launch the app.',
 "When the download finishes, open the file from the notification or Chrome's downloads list and tap Install.": 'When '
                                                                                                                'the '
                                                                                                                'download '
                                                                                                                'finishes, '
                                                                                                                'open '
                                                                                                                'the '
                                                                                                                'file '
                                                                                                                'from '
                                                                                                                'the '
                                                                                                                'notification '
                                                                                                                'or '
                                                                                                                "Chrome's "
                                                                                                                'downloads '
                                                                                                                'list '
                                                                                                                'and '
                                                                                                                'tap '
                                                                                                                'Install.',
 'Windows batch arguments cannot contain double quotes.': 'Windows batch arguments cannot contain '
                                                          'double quotes.',
 'Windows batch execution requires an isolated environment.': 'Windows batch execution requires an '
                                                              'isolated environment.',
 'Worker process error: {exc}': 'Worker process error: {exc}',
 'You already have the necessary Android build tools and Java 17.': 'You already have the '
                                                                    'necessary Android build tools '
                                                                    'and Java 17.',
 'You do not have the required read/write permission for  (missing=0x': 'You do not have the '
                                                                        'required read/write '
                                                                        'permission for  '
                                                                        '(missing=0x',
 'You may see an “Unscanned app” or installation check warning. Verify the source and APK yourself and choose whether to proceed. c2a does not disable warnings or automatically approve installation.': 'You '
                                                                                                                                                                                                         'may '
                                                                                                                                                                                                         'see '
                                                                                                                                                                                                         'an '
                                                                                                                                                                                                         '“Unscanned '
                                                                                                                                                                                                         'app” '
                                                                                                                                                                                                         'or '
                                                                                                                                                                                                         'installation '
                                                                                                                                                                                                         'check '
                                                                                                                                                                                                         'warning. '
                                                                                                                                                                                                         'Verify '
                                                                                                                                                                                                         'the '
                                                                                                                                                                                                         'source '
                                                                                                                                                                                                         'and '
                                                                                                                                                                                                         'APK '
                                                                                                                                                                                                         'yourself '
                                                                                                                                                                                                         'and '
                                                                                                                                                                                                         'choose '
                                                                                                                                                                                                         'whether '
                                                                                                                                                                                                         'to '
                                                                                                                                                                                                         'proceed. '
                                                                                                                                                                                                         'c2a '
                                                                                                                                                                                                         'does '
                                                                                                                                                                                                         'not '
                                                                                                                                                                                                         'disable '
                                                                                                                                                                                                         'warnings '
                                                                                                                                                                                                         'or '
                                                                                                                                                                                                         'automatically '
                                                                                                                                                                                                         'approve '
                                                                                                                                                                                                         'installation.',
 'ZIP entry replacement data must be bytes.': 'ZIP entry replacement data must be bytes.',
 'ZIP64 archives are not supported.': 'ZIP64 archives are not supported.',
 'ZIP64 or split ZIP entries are not supported.': 'ZIP64 or split ZIP entries are not supported.',
 'Zoom': 'Zoom',
 'aapt2 dump badging has no package/version entries.': 'aapt2 dump badging has no package/version '
                                                       'entries.',
 'adb install -r <file>': 'adb install -r <file>',
 'align must be a power of 2.': 'align must be a power of 2.',
 'allowBackup must be a bool.': 'allowBackup must be a bool.',
 'apksigner v2/v3 verification; certSha256=': 'apksigner v2/v3 verification; certSha256=',
 'bool cannot be used as a color value.': 'bool cannot be used as a color value.',
 'c2a_config.json exceeds 4KB.': 'c2a_config.json exceeds 4KB.',
 'esbuild executable not found; falling back to the Babel runtime.': 'esbuild executable not '
                                                                     'found; falling back to the '
                                                                     'Babel runtime.',
 'fit must be one of fullbleed, safe, or contain.': 'fit must be one of fullbleed, safe, or '
                                                    'contain.',
 'import map imports must be an object.': 'import map imports must be an object.',
 'import map scopes must be an object.': 'import map scopes must be an object.',
 'is being used for ': 'is being used for ',
 'max_fraction must be greater than 0 and at most 1.': 'max_fraction must be greater than 0 and at '
                                                       'most 1.',
 'not found.': 'not found.',
 'overwrites it with a different name. Non-interactive execution requires --yes': 'overwrites it '
                                                                                  'with a '
                                                                                  'different name. '
                                                                                  'Non-interactive '
                                                                                  'execution '
                                                                                  'requires --yes',
 'read failed ': 'read failed ',
 'relative reference ': 'relative reference ',
 'resources.arsc must be STORED.': 'resources.arsc must be STORED.',
 'select_scope must be an array of strings.': 'select_scope must be an array of strings.',
 'sparse/offset16 color chunks are not supported.': 'sparse/offset16 color chunks are not '
                                                    'supported.',
 'versionCode is outside the 32-bit range: ': 'versionCode is outside the 32-bit range: ',
 'versionName must be a non-empty string.': 'versionName must be a non-empty string.',
 'zipalign -p -f 4 and -c -v 4 passed': 'zipalign -p -f 4 and -c -v 4 passed',
 'zipalign -p -f 4 failed: ': 'zipalign -p -f 4 failed: ',
 '{size} {mode} frame · iframe CSS viewport {size}px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.': '{size} '
                                                                                                                                   '{mode} '
                                                                                                                                   'frame '
                                                                                                                                   '· '
                                                                                                                                   'iframe '
                                                                                                                                   'CSS '
                                                                                                                                   'viewport '
                                                                                                                                   '{size}px '
                                                                                                                                   '· '
                                                                                                                                   'displays '
                                                                                                                                   'HTML '
                                                                                                                                   'isolated '
                                                                                                                                   'on '
                                                                                                                                   'a '
                                                                                                                                   'separate '
                                                                                                                                   'origin. '
                                                                                                                                   'Only '
                                                                                                                                   'HTTPS '
                                                                                                                                   'CDNs '
                                                                                                                                   'are '
                                                                                                                                   'allowed.',
 '10-inch tablet · standard · 800×1280': '10-inch tablet · standard · 800×1280',
 'Galaxy Tab S4 · 712×1138': 'Galaxy Tab S4 · 712×1138',
 'Galaxy Tab S9 · 640×1024': 'Galaxy Tab S9 · 640×1024',
}
KO: dict[str, str] = {' ACE SID mismatch: Expected=': ' ACE SID 불일치: 예상=',
 ' Cannot execute: ': ' 실행 불가: ',
 ' ConvertSidToStringSidW failed: GetLastError=': ' ConvertSidToStringSidW 실패: GetLastError=',
 ' Description': '  내용',
 ' Download': ' 다운로드·',
 ' Downloading...': ' 다운로드 중…',
 ' Downloading... ': ' 다운로드 중… ',
 ' English message:  message message message message: ': ' 색상 형식이 올바르지 않습니다: ',
 ' Error releasing SID string memory: ': ' SID 문자열 메모리 해제 중 오류: ',
 ' Error uninitializing security descriptor memory: ': ' 보안 설명자 메모리 해제 중 오류: ',
 ' Execution failed: ': ' 실행 실패: ',
 ' Failed to free SID string memory: GetLastError=': ' SID 문자열 메모리 해제 실패: GetLastError=',
 ' Failed to free security descriptor memory: GetLastError=': ' 보안 설명자 메모리 해제 실패: GetLastError=',
 ' Failed to load the Win32 ACL API: ': ' Win32 ACL API를 불러오지 못했습니다: ',
 ' Failed to restrict access permissions: returncode=': ' 접근 권한을 제한하지 못했습니다: returncode=',
 ' Failed to restrict permissions: ': ' 권한을 제한하지 못했습니다: ',
 ' GetAce failed: GetLastError=': ' GetAce 실패: GetLastError=',
 ' GetAclInformation failed: GetLastError=': ' GetAclInformation 실패: GetLastError=',
 ' GetNamedSecurityInfoW failed: Return code=': ' GetNamedSecurityInfoW 실패: 반환 코드=',
 ' No DACL.': ' DACL이 없습니다.',
 ' The ACE has an inheritance flag: AceFlags=0x': ' ACE에 상속 플래그가 있습니다: AceFlags=0x',
 ' The ACE size is too small to contain the SID: AceSize=': ' ACE 크기가 SID를 담기에 작습니다: AceSize=',
 ' The ACE type is not ACCESS_ALLOWED_ACE: AceType=': ' ACE 유형이 ACCESS_ALLOWED_ACE가 아닙니다: AceType=',
 " The current user's SID could not be verified.": ' 현재 사용자 SID를 확인하지 못했습니다.',
 ' The package has not been installed.': ' 패키지가 설치되지 않았습니다',
 ' The task may affect app updates or signatures.': ' 작업은 앱 업데이트 또는 서명에 영향을 줄 수 있습니다.',
 ' Verification failed: ': ' 검증에 실패했습니다: ',
 ' Verified!': ' 검증 완료',
 ' Win32 DACL revalidation failed: ': ' Win32 DACL 재검증 실패: ',
 ' of the package ': ' 패키지의 ',
 '(Empty)': '(없음)',
 ') must be greater than: ': ')보다 커야 합니다: ',
 '-- Check the port value': '--port 값을 확인하세요',
 '--package cannot be used with --fresh-package/--package-salt': '--package는 '
                                                                 '--fresh-package/--package-salt와 '
                                                                 '함께 사용할 수 없습니다',
 '--package-salt must be used with --fresh-package': '--package-salt는 --fresh-package와 함께 사용해야 합니다',
 '--select-scope contains an invalid selector.': '--select-scope에 잘못된 셀렉터가 있습니다',
 '--strict-jsx does not allow a JSX runtime fallback.': '--strict-jsx에서는 JSX 런타임 폴백을 허용하지 않습니다',
 '.html or .htm, one file · up to 30 MB': '.html 또는 .htm 단일 파일 · 최대 30MB',
 '1. HTML input': '1. HTML 입력',
 '1–2 character glyph icon': '1~2자 글리프 아이콘',
 '1–2 grapheme emoji icon': '1~2 grapheme 이모지 아이콘',
 '2. App options': '2. 앱 옵션',
 '3 fonts and licenses available (details with --fonts)': '3개 글꼴·라이선스 사용 가능 (--fonts로 상세)',
 '3. Progress log': '3. 진행 로그',
 '390×844 Portrait frame · iframe CSS viewport 390×844px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.': '390×844 세로 모드 프레임 · iframe CSS 뷰포트 390×844px · 별도 출처에서 격리된 HTML을 표시합니다. HTTPS CDN만 허용됩니다.',
 '4-digit hexadecimal salt for recreating the new package': '새 패키지 재현용 4자리 16진 salt',
 ': New certSha256=': ': 새 certSha256=',
 ': Status File ': ': 상태 파일 ',
 '; Existing installations cannot be updated.': '; 기존 설치본은 업데이트할 수 없습니다.',
 '; Java 17 or later is required': '; Java 17 이상이 필요합니다',
 '; Not a single ACE.': '; 단일 ACE가 아닙니다.',
 '; React script: ': '; React 스크립트: ',
 '<buildId>Preserve $C2A_HOME/work/': '$C2A_HOME/work/<buildId>를 보존합니다',
 'A color must be #RRGGBB, #AARRGGBB, or a 32-bit integer.': '색상은 #RRGGBB, #AARRGGBB 또는 32-bit '
                                                             '정수여야 합니다',
 'A data URI exceeds 100 KB': '100KB 초과 data URI가 있습니다',
 'A declared permission for internal AndroidX library behavior.': 'AndroidX 라이브러리 내부 동작을 위한 선언 '
                                                                  '권한입니다.',
 'A fullbleed icon may be clipped at the edges by the circular launcher mask.': 'fullbleed 아이콘은 원형 '
                                                                                '런처 마스크에서 가장자리가 잘릴 '
                                                                                '수 있습니다',
 'ANDROID_HOME is not set or the path does not exist.': 'ANDROID_HOME이 설정되지 않았거나 경로가 없습니다',
 'APK build tools are not installed on this computer. The button installs them from the official distribution.': '이 '
                                                                                                                 '컴퓨터에 '
                                                                                                                 'APK '
                                                                                                                 '제작에 '
                                                                                                                 '필요한 '
                                                                                                                 '도구가 '
                                                                                                                 '없습니다. '
                                                                                                                 '버튼을 '
                                                                                                                 '누르면 '
                                                                                                                 '공식 '
                                                                                                                 '배포처에서 '
                                                                                                                 '자동으로 '
                                                                                                                 '설치합니다.',
 'APK download started. Check your downloads folder.': 'APK 다운로드를 시작했어요. 다운로드 폴더를 확인하세요.',
 'APK entries requiring ZIP64-sized fields are not supported.': 'ZIP64가 필요한 크기의 APK 엔트리는 지원하지 않습니다',
 'APK installation guide': 'APK 설치 안내',
 'APK permissions and identity': 'APK 권한·식별 정보',
 'APK size': 'APK 크기',
 'APK/Report Output Directory': 'APK/리포트 출력 디렉터리',
 'APKs requiring ZIP64 are not supported.': 'ZIP64가 필요한 APK는 지원하지 않습니다',
 'Access Token (automatically generated if omitted)': '접속 토큰(생략하면 자동 생성)',
 'Actual': ', 실제=',
 'Actual {source} permissions ({count})': '실제 {source} 권한 ({count}개)',
 'After saving state.json, check the JSON and package key.': 'state.json을 보존한 뒤 JSON과 패키지 키를 확인하세요',
 'All': '전체',
 'Allow': '허용',
 'Allowed CSS Selectors (Repeatable)': '선택 허용 CSS 셀렉터(반복 가능)',
 'An ARGB color must be within the 32-bit range.': 'ARGB 색상은 32-bit 범위여야 합니다',
 'An HTML file or pasted HTML is required.': 'HTML 파일 또는 붙여넣은 HTML이 필요합니다',
 'An HTML string is required.': 'HTML 문자열이 필요합니다',
 'An authenticated session is required.': '인증된 세션이 필요합니다.',
 'An error occurred during installation: {exc}': '설치 중 오류가 발생했습니다: {exc}',
 'Android backup is disabled in the configuration.': 'Android 백업 기능이 비활성화된 설정입니다.',
 'Android backup is enabled in the configuration.': 'Android 백업 기능이 허용된 설정입니다.',
 'App name': '앱 이름',
 'App name to display in the launcher': '런처에 표시할 앱 이름',
 'Approximate preview': '근사 미리보기',
 'Automatic': '자동',
 'Background color (optional)': '배경색(선택)',
 'Bake the template again.': '템플릿을 다시 베이킹하세요',
 'Binary input contains NUL bytes': 'NUL 바이트가 포함된 바이너리 입력입니다',
 'Both the package status and the backup are corrupted: ': '패키지 상태와 백업이 모두 손상되었습니다: ',
 'Browser ≠ WebView · localStorage is not supported': '브라우저 ≠ WebView · localStorage 미지원',
 'Build APK': 'APK 만들기',
 'Build complete · APK ready': '빌드 완료 · APK 준비됨',
 'Build output file already exists: ': '빌드 출력 파일이 이미 있습니다: ',
 'Build report': '빌드 리포트',
 'Build tools are available.': '빌드 도구를 사용할 수 있습니다.',
 'Build tools must be installed': '빌드 도구 설치 필요',
 'Bundled asset seeking may be limited because <video>/<audio> is present': '<video>/<audio>가 있어 '
                                                                            '번들 자산 시킹이 제한될 수 있습니다',
 'Bundled fonts cannot be used (': '번들 글꼴을 사용할 수 없습니다 (',
 'C2A_HOME cannot be placed inside the repository: ': 'C2A_HOME은 저장소 내부에 둘 수 없습니다: ',
 'CSS selectorcheck it': 'CSS selector를 확인하세요',
 'Canceled.': '취소했습니다.',
 'Cannot be read as': '으로 읽을 수 없습니다',
 'Cannot read as UTF-8 (document declares: ': 'UTF-8로 읽을 수 없습니다(문서 표기: ',
 'Cannot read input file: ': '입력 파일을 읽을 수 없습니다: ',
 'Canvas-only API detected: ': 'Canvas 전용 API 감지: ',
 'Check 4-byte alignment of STORED entries.': 'STORED 엔트리의 4바이트 정렬을 확인하세요',
 'Check ANDROID_HOME/PATH or run c2a setup.': 'ANDROID_HOME/PATH를 확인하거나 c2a setup을 실행하세요',
 'Check JRE and the official apksigner.jar': 'JRE와 공식 apksigner.jar를 확인하세요',
 'Check dog': '개 확인',
 'Check file access permissions and the path': '파일 접근 권한과 경로를 확인하세요',
 'Check for PNG/JPEG or 1–2 grapheme emojis/glyphs': 'PNG/JPEG 또는 1~2 grapheme 이모지/글리프를 확인하세요',
 'Check for Service Worker/Worker usage': 'Service Worker/Worker 사용을 확인하세요',
 'Check the --name value.': '--name 값을 확인하세요',
 'Check the --preview-port value.': '--preview-port 값을 확인하세요',
 'Check the --version-name value.': '--version-name 값을 확인하세요',
 'Check the 15 paths in template/manifest.json': 'template/manifest.json의 15개 경로를 확인하세요',
 'Check the 18-character package rule.': '18자 패키지 규칙을 확인하세요',
 'Check the APK signing step and file integrity.': 'APK 서명 단계와 파일 무결성을 확인하세요',
 'Check the AXML patch results and aapt2 dump badging.': 'AXML 패치 결과와 aapt2 dump badging을 확인하세요',
 'Check the AXML value patch results': 'AXML 값 패치 결과를 확인하세요',
 'Check the Android SDK tools and Java runtime environment.': 'Android SDK 도구와 Java 실행 환경을 확인하세요',
 'Check the C2A_HOME/keys permission.': 'C2A_HOME/keys 권한을 확인하세요',
 'Check the HTML patch.': 'HTML 패치를 확인하세요',
 'Check the HTML text file': 'HTML 텍스트 파일을 확인하세요',
 'Check the P1-4 contract (alias=c2a, minSdk=24).': 'P1-4 계약(alias=c2a, minSdk=24)을 확인하세요',
 'Check the PKCS12 key and signing-tool errors.': 'PKCS12 키와 서명 도구의 오류를 확인하세요',
 'Check the ZIP writer output path.': 'ZIP writer 출력 경로를 확인하세요',
 'Check the aligned unsigned APK path.': '정렬된 unsigned APK 경로를 확인하세요',
 'Check the apksigner output and C2A_HOME/state.': 'apksigner 출력과 C2A_HOME/state를 확인하세요',
 'Check the binary AndroidManifest.xml.': '바이너리 AndroidManifest.xml을 확인하세요',
 'Check the binary manifest and resource table.': '바이너리 매니페스트와 리소스 테이블을 확인하세요',
 'Check the build environment and templates': '빌드 환경과 템플릿을 점검합니다',
 'Check the build pipeline result.': '빌드 파이프라인의 결과를 확인하세요',
 'Check the c2a signing-key generation step.': 'c2a 서명 키 생성 단계를 확인하세요',
 'Check the file permissions of C2A_HOME.': 'C2A_HOME의 파일 권한을 확인하세요',
 'Check the input and C2A_HOME permissions.': '입력과 C2A_HOME 권한을 확인하세요',
 'Check the key generation in the status file.': '상태 파일의 키 세대를 확인하세요',
 'Check the option values.': '옵션 값을 확인하세요',
 'Check the package and version attributes in the APK manifest.': 'APK 매니페스트의 package와 버전 속성을 '
                                                                  '확인하세요',
 'Check the pasted HTML.': '붙여넣은 HTML을 확인하세요',
 'Check the path and filename': '경로와 파일명을 확인하세요',
 'Check the path for Android Build Tools 36.0.0': 'Android Build Tools 36.0.0 경로를 확인하세요',
 'Check the permissions of the $C2A_HOME/keys directory and the installation of cryptography.': '$C2A_HOME/keys '
                                                                                                '디렉터리 '
                                                                                                '권한과 '
                                                                                                'cryptography '
                                                                                                '설치를 '
                                                                                                '확인하세요',
 'Check the signed output path.': '서명 출력 경로를 확인하세요',
 'Check the state file': 'state 파일을 확인하세요',
 'Check the supported encoding names': '지원되는 인코딩 이름을 확인하세요',
 'Check the template APK again.': '템플릿 APK를 다시 확인하세요',
 'Check the template APK and ZIP entry layout.': '템플릿 APK와 ZIP 엔트리 구성을 확인하세요',
 'Check the template path and icon mapping.': '템플릿 경로와 icon mapping을 확인하세요',
 'Check the template resource table.': '템플릿 리소스 테이블을 확인하세요',
 'Check the tool path or run c2a setup.': '도구 경로를 확인하거나 c2a setup을 실행하세요',
 'Check the unzipped executable file and the Java version.': '압축을 푼 실행 파일과 Java 버전을 확인합니다.',
 'Check the values in the options panel.': '옵션 패널의 값을 확인하세요',
 'Check the versionCode and the out directory.': '상태 versionCode와 out 디렉터리를 확인하세요',
 'Check the zipalign/ZIP replacement steps': 'zipalign/ZIP 교체 단계를 확인하세요',
 'Check your network connection and try again.': '네트워크 연결을 확인한 뒤 다시 실행하세요',
 'Checking backup settings…': '백업 설정 확인 중…',
 'Checking network settings…': '네트워크 설정을 확인하는 중…',
 'Checking the build tool installation status.': '빌드 도구 설치 상태를 확인하고 있습니다.',
 'Checking the official installation files.': '공식 설치 파일을 확인하고 있습니다.',
 'Choose HTML file': 'HTML 파일 선택',
 'Choose an HTML file.': 'HTML 파일을 선택하세요.',
 'Choose another PNG/JPEG file.': '다른 PNG/JPEG 파일을 선택하세요',
 'Choose icon file': '아이콘 파일 선택',
 'Choose only one icon input: a file, emoji, or glyph.': '아이콘 입력은 파일, 이모지, 글리프 중 하나만 선택할 수 있습니다',
 'Choose or drop an HTML file': 'HTML 파일 선택 또는 드롭',
 'Choose project folder': '프로젝트 폴더 선택',
 'Choose project ZIP': '프로젝트 ZIP 선택',
 'Circle/Squarecl/Squiggle Preview PNG Path': '원형/스퀘어클/스퀴클 미리보기 PNG 경로',
 'Compare the key store with the package-specific status file.': '키 저장소와 패키지별 상태 파일을 대조하세요',
 'Complete the key rotation again or recover the key vault.': '키 회전을 다시 완료하거나 키 저장소를 복구하세요',
 'Complete · APK is ready to download': '완료 · APK를 다운로드할 수 있습니다',
 'Confirm execution': '실행 확인',
 'Connect the computer and phone to the same Wi‑Fi. Enter one of the addresses below in Chrome on the phone to download the APK.': '컴퓨터와 '
                                                                                                                                   '휴대폰을 '
                                                                                                                                   '같은 '
                                                                                                                                   'Wi‑Fi에 '
                                                                                                                                   '연결하세요. '
                                                                                                                                   '아래 '
                                                                                                                                   '주소를 '
                                                                                                                                   '휴대폰 '
                                                                                                                                   'Chrome '
                                                                                                                                   '주소창에 '
                                                                                                                                   '입력하면 '
                                                                                                                                   'APK를 '
                                                                                                                                   '받을 '
                                                                                                                                   '수 '
                                                                                                                                   '있습니다.',
 "Connect the phone and computer to the same Wi‑Fi, then open one of the addresses below in the phone's browser.": '휴대폰과 '
                                                                                                                   '컴퓨터를 '
                                                                                                                   '같은 '
                                                                                                                   'Wi‑Fi에 '
                                                                                                                   '연결한 '
                                                                                                                   '뒤, '
                                                                                                                   '아래 '
                                                                                                                   '주소를 '
                                                                                                                   '휴대폰 '
                                                                                                                   '브라우저에서 '
                                                                                                                   '여세요.',
 'Connected to c2a serve.': 'c2a serve에 연결되었습니다.',
 'Contain': '맞춤',
 'Conversion completed.': '변환이 완료됐습니다',
 'Converting': '변환 중',
 'Copy address': '주소 복사',
 'Copy command': '명령 복사',
 'Could not check the backup setting.': '백업 설정을 확인할 수 없습니다.',
 'Could not check the package or signing fingerprint.': '패키지·서명 지문을 확인할 수 없습니다.',
 'Could not check tool status.': '도구 상태를 확인하지 못했습니다.',
 'Could not find package/version in the aapt2 dump badging output.': 'aapt2 dump badging 결과에서 '
                                                                     'package/version을 찾지 못했습니다',
 'Could not load APK permission information.': 'APK 권한 정보를 불러오지 못했습니다.',
 'Could not load connection instructions.': '접속 안내를 불러오지 못했습니다.',
 'Could not read APK metadata. Check Android SDK Build Tools and the template APK.': 'APK 메타데이터를 '
                                                                                     '읽을 수 없습니다. '
                                                                                     'Android SDK '
                                                                                     'Build Tools와 '
                                                                                     '템플릿 APK를 '
                                                                                     '확인하세요.',
 'Could not read the HTML file.': 'HTML 파일을 읽지 못했습니다.',
 'Could not read the template manifest contract: ': '템플릿 manifest 계약을 읽지 못했습니다: ',
 'Could not refresh the preview.': '미리보기를 갱신하지 못했습니다.',
 'Could not resolve the existing import map for React ESM.': 'React ESM을 위한 기존 import map을 해석할 수 '
                                                             '없습니다',
 'Could not resolve the import map.': 'import map을 해결할 수 없습니다',
 'Could not start installation.': '설치를 시작하지 못했습니다.',
 'Data-descriptor/encrypted ZIP entries are not supported.': '데이터 디스크립터/암호화 ZIP 엔트리는 지원하지 않습니다',
 'Default': '기본',
 'Device preset': '기기 프리셋',
 'Different from package=': '과 달라 package=',
 'Downgrade relative file references to warnings': '상대 파일 참조를 경고로 낮춥니다',
 'Download APK · retry with a new download if interrupted': 'APK 다운로드 · 중단되면 새 다운로드로 재시도',
 'Drop an HTML file here': 'HTML 파일을 여기에 놓으세요',
 'Drop file': '파일 드롭',
 'E0703: HTML input exceeds 30 MB.': 'E0703: HTML 입력은 30MB를 초과합니다.',
 'Emoji font not found (NotoColorEmoji.ttf).': '이모지 글꼴을 찾을 수 없습니다 (NotoColorEmoji.ttf)',
 'Enter the complete HTML from the Canvas Code view': 'Canvas Code 뷰의 전체 HTML을 입력하세요',
 'Entering…': '입력 중…',
 'Example: A': '예: A',
 'Executable file verified (the -h option is not supported in this version of Build Tools)': '실행 '
                                                                                             '파일 '
                                                                                             '확인됨 '
                                                                                             '(-h '
                                                                                             '옵션은 '
                                                                                             '이 '
                                                                                             'Build '
                                                                                             'Tools '
                                                                                             '버전에서 '
                                                                                             '지원되지 '
                                                                                             '않음)',
 'Existing app ': '기존 앱 ',
 'Export analysis report as JSON': '분석 리포트를 JSON으로 출력',
 'External host: ': '외부 호스트: ',
 'Extract the official Android tools and Java to a temporary folder.': '공식 Android 도구와 Java를 임시 '
                                                                       '폴더에 풉니다.',
 'Extraction was stopped to protect the installation files.': '설치 파일을 보호하기 위해 압축을 중단했습니다',
 'Failed': '실패',
 'Failed to connect to the official download: ': '공식 다운로드에 연결하지 못했습니다: ',
 'Failed to generate or save the PKCS#12 signing key: ': 'PKCS#12 서명 키를 생성하거나 저장하지 못했습니다: ',
 'Failed to install managed build tool: ': '관리형 빌드 도구 설치에 실패했습니다: ',
 'Failed to launch the tool to be installed: ': '설치할 도구를 실행하지 못했습니다: ',
 'Failed to move the old version status file to the package-specific file: ': '구버전 상태 파일을 패키지별 파일로 '
                                                                              '옮기지 못했습니다: ',
 'Failed to re-verify PKCS#12 file permissions: ': 'PKCS#12 파일 권한을 재검증하지 못했습니다: ',
 'Failed to read JRE archive file: ': 'JRE 아카이브 파일을 읽지 못했습니다: ',
 'Failed to read master.key: ': 'master.key를 읽지 못했습니다: ',
 'Failed to read or verify the PKCS#12 certificate: ': 'PKCS#12 인증서를 읽거나 검증하지 못했습니다: ',
 'Failed to read the allowBackup value of the final APK.': '최종 APK의 allowBackup 값을 읽지 못했습니다',
 'Failed to restrict PKCS#12 file permissions: ': 'PKCS#12 파일 권한을 제한하지 못했습니다: ',
 'Failed to restrict master.key permissions': 'master.key 권한을 제한하지 못했습니다',
 'Failed to start the worker: {exc}': '워커를 시작하지 못했습니다: {exc}',
 'Failed to validate the final APK manifest value': '최종 APK 매니페스트 값 검증에 실패했습니다',
 'Failed to verify aapt2 execution: ': 'aapt2 실행 검증에 실패했습니다: ',
 'Failed to verify the JRE version to be installed: ': '설치할 JRE 버전 확인에 실패했습니다: ',
 'Failed to verify the execution of apksigner.jar: ': 'apksigner.jar 실행 검증에 실패했습니다: ',
 'Fell back to the original JSX and Babel runtime for the entire document.': '전체 문서를 원본 JSX와 Babel '
                                                                             '런타임으로 폴백했습니다',
 'Fix the JSX or install esbuild.': 'JSX를 수정하거나 esbuild를 설치하세요',
 'Fix the JSX syntax or use --jsx runtime.': 'JSX 문법을 수정하거나 --jsx runtime을 사용하세요',
 'Fix the import map JSON.': 'import map JSON을 수정하세요',
 'Fix the import map.': 'import map을 수정하세요',
 'Fixed-width candidate: ': '고정 폭 후보: ',
 'Font Manager': '글꼴',
 'Font not found: DejaVuSans-Bold.ttf.': '글꼴을 찾을 수 없습니다: DejaVuSans-Bold.ttf',
 'Full bleed': '전체 채움',
 'Generate 15 adaptive and legacy icons': '적응형·레거시 아이콘 15개를 생성하세요',
 'Generate only patch and analysis reports': '패치·분석 리포트만 생성',
 'Generated 10 adaptive and 5 legacy icons': '적응형 10장 + 레거시 5장 생성',
 'Get the APK on a phone': '휴대폰에서 APK 받기',
 'Glyph Foreground Color #RRGGBB': '글리프 전경색 #RRGGBB',
 'HTML patch complete; JSX=': 'HTML 패치 완료; JSX=',
 'Icon': '아이콘',
 'Icon emoji': '아이콘 이모지',
 'Icon fit': '아이콘 맞춤',
 'Icon input or options are invalid: ': '아이콘 입력 또는 옵션이 올바르지 않습니다: ',
 'Icon/Theme Background Color #RRGGBB': '아이콘/테마 배경색 #RRGGBB',
 'If you want a new package, use --fresh-package.': '새 패키지를 원하면 --fresh-package를 사용하세요',
 'Immersive': '몰입형',
 'Include external files in the HTML or use --allow-multifile': '외부 파일을 HTML에 포함하거나 '
                                                                '--allow-multifile을 사용하세요',
 'Included for compatibility with older Android devices.': '오래된 Android 기기와의 호환을 위해 포함된 선언입니다.',
 'Input character encoding (e.g., utf-8, cp949)': '입력 문자 인코딩(예: utf-8, cp949)',
 'Input exceeds 30 MB (': '입력이 30MB를 초과했습니다(',
 'Input file not found: ': '입력 파일을 찾을 수 없습니다: ',
 'Input is empty': '입력이 비었습니다',
 'Input method': '입력 방식',
 'Input title': '입력 제목',
 'Input: ': '입력: ',
 'Install Java 17 or later, or run c2a setup.': 'Java 17 이상을 설치하거나 c2a setup을 실행하세요',
 'Install Location ': '설치 위치: ',
 'Install build tools automatically': '빌드 도구 자동 설치',
 'Install esbuild or use --jsx runtime.': 'esbuild를 설치하거나 --jsx runtime을 사용하세요',
 'Install from a computer (for developers)': '컴퓨터에서 설치하기 (개발자용)',
 'Installation complete': '설치 완료',
 'Installation failed': '설치 실패',
 'Installed': '설치됨',
 'Installing…': '설치 중…',
 'Invalid Modified UTF-8 bytes.': '잘못된 Modified UTF-8 바이트입니다',
 'Invalid package identifier: ': '유효하지 않은 패키지 식별자입니다: ',
 'It is currently available only on this computer. To open it on a phone, check the network settings in Technical details.': '현재는 '
                                                                                                                             '이 '
                                                                                                                             '컴퓨터에서만 '
                                                                                                                             '사용할 '
                                                                                                                             '수 '
                                                                                                                             '있어요. '
                                                                                                                             '휴대폰에서 '
                                                                                                                             '열려면 '
                                                                                                                             'Technical '
                                                                                                                             'details의 '
                                                                                                                             '네트워크 '
                                                                                                                             '설정을 '
                                                                                                                             '확인하세요.',
 'Item': '항목',
 'JRE archive hard link target not found: ': 'JRE 아카이브 하드 링크 대상을 찾지 못했습니다: ',
 'JSX handling': 'JSX 처리',
 'JSX transformation is disabled; keeping the runtime transformation setting.': 'JSX 변환을 끄셨습니다; '
                                                                                '런타임 변환 설정을 유지합니다',
 'JSX will be transformed by the Babel runtime.': 'JSX를 Babel 런타임에서 변환합니다',
 'Java executable file not found': 'java 실행 파일을 찾을 수 없습니다',
 'Java executable not found.': 'Java 실행 파일을 찾을 수 없습니다',
 'Java not installed': 'java 미설치',
 'Job {jobId} started': '작업 {jobId} 시작',
 'Key generation must be an integer greater than or equal to 0.': 'key generation은 0 이상의 정수여야 합니다',
 'Korean': '한국어',
 'LICENSE ': '; 라이선스 ',
 'Landscape': '가로',
 'Launch the local Web UI': '로컬 Web UI를 실행합니다',
 'List the statuses of saved packages': '저장된 패키지 상태를 나열',
 'Loading guide data…': '안내 데이터를 불러오는 중…',
 'Loading preview…': '미리보기 불러오는 중…',
 'Lock': '고정',
 "Make sure it's an official Build Tools archive that's compatible with your host.": '호스트와 맞는 공식 '
                                                                                     'Build Tools '
                                                                                     '아카이브인지 확인하세요',
 'Manage the status and keys for each package': '패키지별 상태와 키를 관리합니다',
 'Manifest Value & Splash Color Patch': '매니페스트 값·스플래시 색상 패치',
 'Manually specify an 18-character package name': '18자 패키지명을 직접 지정',
 'Map it explicitly in the import map.': 'import map에 명시적으로 매핑하세요',
 'May be needed only to save internet downloads on Android 9 and earlier devices.': 'Android 9 이하 '
                                                                                    '기기에서 인터넷 '
                                                                                    '다운로드를 저장할 때만 '
                                                                                    '필요할 수 있습니다.',
 'Missing ': '누락: ',
 'Missing <html> or <body> tag': '<html> 또는 <body> 태그가 없습니다',
 'Modify the template if the attribute must be added.': '속성 추가가 필요한 경우 템플릿을 수정하세요',
 'Moved the existing import map before the first type=module script.': '기존 import map을 첫 '
                                                                       'type=module 스크립트 앞으로 '
                                                                       '이동했습니다',
 'Multi-disk ZIPs are not supported.': '다중 디스크 ZIP은 지원하지 않습니다',
 'Name for Package Guidance': '패키지 유도용 이름',
 'Name of this app ': '이 앱 이름 ',
 'No <head> was present; one was synthesized automatically.': '<head>가 없어 자동으로 합성했습니다',
 'No APK artifact was produced.': 'APK 산출물이 없습니다',
 'No certificate in PKCS#12': 'PKCS#12에 인증서가 없습니다',
 'No executable file in Temurin JRE: bin/': 'Temurin JRE에 실행 파일이 없습니다: bin/',
 'No schema or contract key in manifest.json': 'manifest.json에 schema 또는 contract 키가 없습니다',
 'No supported strike is available.': '지원되는 strike가 없습니다',
 'No template APK available': '템플릿 APK가 없습니다',
 'No web dependencies': '웹 의존성이 없습니다',
 'None': '없음',
 'None available': '사용 가능한 항목 없음',
 'Not a JSON object: ': 'JSON 객체가 아닙니다: ',
 'Off': '끔',
 'Official Archive ': '공식 아카이브 ',
 'Offline hosts': '오프라인 호스트',
 'On a device with USB debugging enabled, you can use Android SDK Platform-Tools.': 'USB 디버깅을 켠 '
                                                                                    '기기에서는 Android '
                                                                                    'SDK '
                                                                                    'Platform-Tools를 '
                                                                                    '이용할 수 있습니다.',
 'On the phone, open one of the addresses shown above and download the APK file.': '휴대폰에서 위에 표시된 '
                                                                                   '주소를 열고 APK 파일을 '
                                                                                   '다운로드합니다.',
 'Only the official Temurin JRE version 17 or higher can be installed.': 'Java 17 이상인 공식 Temurin '
                                                                         'JRE만 설치할 수 있습니다',
 'Open the UI in your browser': '브라우저에서 UI를 엽니다',
 'Open the authenticated address to see phone connection instructions and the APK guide.': '인증된 '
                                                                                           '주소로 '
                                                                                           '접속하면 '
                                                                                           '휴대폰 연결 '
                                                                                           '방법과 '
                                                                                           'APK '
                                                                                           '안내가 '
                                                                                           '표시됩니다.',
 'Options must be a JSON object.': '옵션은 JSON 객체여야 합니다',
 'Or PNG/JPEG': '또는 PNG/JPEG',
 'Or letter': '또는 글자',
 'Orientation': '방향',
 'Original APK permission declaration': 'APK 원본 권한 선언',
 'Output as NDJSON event': 'NDJSON 이벤트로 출력',
 'Overlapping HTML patch edits.': '겹치는 HTML 패치 편집입니다',
 'Overwrite with': '으로 덮어씁니다',
 'P1-4 requires v2 and v3 signatures.': 'P1-4는 v2와 v3 서명을 요구합니다',
 'P1-5 permits only apksigner path C': 'P1-5에서는 apksigner 경로 C만 사용할 수 있습니다',
 'PKCS#12 does not have a P-256 private key': 'PKCS#12에 P-256 개인 키가 없습니다',
 'PNG/JPEG Launcher Icon Path': 'PNG/JPEG 런처 아이콘 경로',
 'Package': '패키지',
 'Package name to continue ': '계속하려면 패키지명 ',
 'Package {package}': '패키지 {package}',
 'Padded approximation': '패딩 근사',
 'Parse HTML input': 'HTML 입력을 분석합니다',
 'Passed apksigner verify, aapt2 badging, manifest, and alignment verification': 'apksigner '
                                                                                 'verify, aapt2 '
                                                                                 'badging, 매니페스트 및 '
                                                                                 '정렬 검증 통과',
 'Paste': '붙여넣기',
 'Paste HTML copied from the Canvas Code view': 'Canvas Code 뷰에서 복사한 HTML을 붙여넣으세요',
 'Paste the complete HTML source, not a file path. Up to 30 MB.': '파일 경로 대신 HTML 소스 전체를 붙여넣으세요. 최대 '
                                                                  '30MB까지 입력할 수 있습니다.',
 'Patch the HTML and generate a signed APK.': 'HTML을 패치하고 서명된 APK를 생성합니다',
 'Plain HTTP external resource: ': '평문 HTTP 외부 리소스: ',
 'Please check the downloaded file again.': '다운로드 파일을 다시 확인하세요',
 'Please enter: ': '을 입력하세요: ',
 'Portrait': '세로',
 'Prepare APK build tools': 'APK 만들기 도구 준비',
 'Prepare the official Android build tools and Java 17': '공식 Android 빌드 도구와 Java 17을 준비합니다',
 'Prepare the official tool for .': '용 공식 도구를 준비합니다.',
 'Preparing for installation…': '설치 준비 중…',
 'Preserve the state file and restore it manually.': 'state 파일을 보존하고 수동으로 복구하세요',
 'Preserve your existing job and rerun it with a different build ID.': '기존 작업을 보존하고 다른 빌드 ID로 다시 '
                                                                       '실행하세요',
 'Preview Device preset': '미리보기 Device preset',
 'Preview server response error': '미리보기 서버 응답 오류',
 'Print the version': '버전을 출력합니다',
 'Processed locally · authentication uses an HttpOnly session cookie': '로컬에서 처리 · 인증은 HttpOnly 세션 '
                                                                       '쿠키',
 'Progress': '진행률',
 'Promote warning to error': '경고를 오류로 승격합니다',
 'Prompt for a new app package': '새 앱 패키지를 유도합니다',
 'Python 3.11 or later is required.': 'Python 3.11 이상이 필요합니다',
 'Re-bake the unsigned template': '서명되지 않은 템플릿을 다시 베이킹하세요',
 'Re-bake with python tools/bake_template.py': 'python tools/bake_template.py로 재베이킹하세요',
 'React 19 or a React 19-specific API was detected': 'React 19 버전 또는 전용 API가 감지됐습니다',
 'React Global: ': 'React 전역: ',
 'React globals are used, but runtime injection is disabled.': 'React 전역을 사용하지만 런타임 주입을 껐습니다',
 'Ready': '준비됨',
 'Recheck the official Build Tools archive': '공식 Build Tools 아카이브를 다시 확인하세요',
 'Reduce the HTML input to 30 MB or less': 'HTML 입력을 30MB 이하로 줄이세요',
 'Reduce the HTML input to 30 MB or less.': 'HTML 입력은 30MB 이하로 줄여 주세요.',
 'Reduce the HTML to 30MB or less.': 'HTML을 30MB 이하로 줄이세요',
 'Reduce the icon file size.': '아이콘 파일 크기를 줄이세요',
 'Reduce the input and build again at 20MB or less.': '입력을 줄여 20MB 이하로 다시 빌드하세요',
 'Reduce the input blocks or use --jsx runtime.': '입력 블록을 줄이거나 --jsx runtime을 사용하세요',
 'Refreshing preview…': '미리보기 갱신 중…',
 'Reinstall managed tools even if system tools are available': '시스템 도구가 있어도 관리형 도구를 다시 설치',
 'Relative-path external file reference ': '상대 경로 외부 파일 참조 ',
 'Relative-path external file reference: ': '상대 경로 외부 파일 참조: ',
 'Remove the status file for this package': '이 패키지의 상태 파일을 제거',
 'Removed': '제거됨',
 'Replace ZIP entry; resources.arsc=STORED': '개 ZIP 엔트리 교체; resources.arsc=STORED',
 'Replace and install the verified tools in C2A_HOME/tools.': '확인된 도구를 C2A_HOME/tools에 교체 설치합니다.',
 'Replace only the manifest, web assets, 15 launcher PNGs, and patched resources.arsc.': '매니페스트·웹 '
                                                                                         '자산·15개 '
                                                                                         '런처 '
                                                                                         'PNG·패치된 '
                                                                                         'resources.arsc만 '
                                                                                         '교체하세요',
 'Replace the signing certificate for . Existing installations cannot be updated.': '의 서명 인증서를 '
                                                                                    '교체합니다. 기존 '
                                                                                    '설치본은 업데이트할 수 '
                                                                                    '없습니다.',
 'Request error': '요청 오류',
 'Request failed': '요청 실패',
 'Request received.': '요청을 받았습니다',
 'Requesting': '요청 중',
 'Required items: {missing}': '필요 항목: {missing}',
 'ResTable_entry exceeds the type chunk.': 'ResTable_entry가 type 청크를 벗어납니다',
 'Res_value exceeds the type chunk.': 'Res_value가 type 청크를 벗어납니다',
 'Reset Status': '상태 초기화',
 'Resolve': '를 해결하세요',
 'Restart c2a serve.': 'c2a serve를 다시 시작하세요',
 'Restore the bundled fonts or run c2a doctor --fonts.': '번들 글꼴을 복구하거나 c2a doctor --fonts로 점검하세요',
 'Restore the bundled fonts.': '번들 글꼴을 복구하세요',
 'Restore the key file from a secure backup': '키 파일을 안전한 백업에서 복구하세요',
 'Result': '결과',
 'Review the host platform and official tool architecture': '호스트 플랫폼과 공식 도구 아키텍처를 확인하세요',
 'Rotate the persistent signing key for this package': '이 패키지의 영속 서명 키를 회전',
 'Rotate to landscape': 'Landscape로 회전',
 'Rotate to portrait': 'Portrait로 회전',
 'Run c2a doctor --fonts.': 'c2a doctor --fonts로 점검하세요',
 "Run pip install 'c2a[web]'": "pip install 'c2a[web]'을 실행하세요",
 'Runtime': '런타임',
 'SHA-256 mismatch: manifest=': 'SHA-256 불일치: manifest=',
 'Safe area': '안전 영역',
 'Select a PNG or JPEG file.': 'PNG 또는 JPEG를 선택하세요',
 'Select a single .html/.htm file or paste the complete HTML.': '단일 .html/.htm 파일을 선택하거나 HTML 전체를 '
                                                                '붙여넣으세요',
 'Select an .html or .htm file.': '.html 또는 .htm 파일을 선택하세요',
 'Selection tools ': '선택 도구 ',
 'Set C2A_HOME to a directory outside the repository.': 'C2A_HOME을 저장소 밖의 디렉터리로 지정하세요',
 'Show font installation status in detail': '글꼴 설치 상태를 자세히 표시',
 'Sign the unsigned APK to a separate output file.': 'unsigned APK를 별도 출력 파일로 서명하세요',
 'Signing Key Rotation': '서명 키 회전',
 'Signing SHA-256 {fingerprint}': '서명 SHA-256 {fingerprint}',
 'Single HTML file to analyze': '분석할 단일 HTML 파일',
 'Single HTML file to build': '빌드할 단일 HTML 파일',
 'Skip confirmation to overwrite in Strict Mode': '엄격 모드 덮어쓰기 확인을 생략합니다',
 'Skip warning confirmation twice': '경고 확인을 두 번 생략',
 'Specified encoding ': '지정한 인코딩 ',
 'Specified package slug ': '명시한 package slug ',
 'Specify --fresh-package': '--fresh-package를 지정하세요',
 'Specify --yes to confirm updating the existing app': '기존 앱 업데이트를 확인하려면 --yes를 지정하세요',
 'Specify a larger integer for --version-code.': '--version-code에 더 큰 정수를 지정하세요',
 'Specify a package yourself or generate a new one.': '직접 패키지를 지정하거나 새 패키지를 유도하세요',
 'Specify a value from 1 to 2147483647': '1~2147483647 범위에서 지정하세요',
 'Specify a value other than 8788 for the UI port.': 'UI 포트는 8788 이외의 값을 지정하세요',
 'Specify an HTML file': 'HTML 파일을 지정하세요',
 'Specify html and name.': 'html과 name을 지정하세요',
 'Specify only P1 build options.': 'P1 build 옵션만 지정하세요',
 'Specify only one of an icon file, emoji, or glyph.': '아이콘 파일·이모지·글리프 중 하나만 지정하세요',
 'Specify only one of icon, emoji, or glyph.': 'icon, emoji, glyph 중 하나만 지정할 수 있습니다',
 'Specify the 4hex value for --package-salt.': '--package-salt에 4hex 값을 지정하세요',
 'Specify the source character encoding with --encoding': '--encoding으로 원본 문자 인코딩을 지정하세요',
 'Supported platforms are Windows x64, Linux x64, and macOS x64/arm64.': '지원 플랫폼은 Windows x64, '
                                                                         'Linux x64, macOS '
                                                                         'x64/arm64입니다',
 'Switch to landscape mode': '가로 모드로 전환',
 'Technical details': '기술 상세 보기',
 'Template manifest.json is missing': '템플릿 manifest.json이 없습니다',
 'Temurin JRE 17 asset not found: ': 'Temurin JRE 17 자산을 찾지 못했습니다: ',
 'Text selection': '텍스트 선택',
 'The APK build tools are not ready. Click the automatic installation button at the top.': 'APK 제작 '
                                                                                           '도구가 '
                                                                                           '준비되지 '
                                                                                           '않았습니다. '
                                                                                           '상단의 자동 '
                                                                                           '설치 버튼을 '
                                                                                           '눌러 '
                                                                                           '주세요.',
 'The Adoptium JRE metadata JSON is invalid.': 'Adoptium JRE 메타데이터 JSON이 올바르지 않습니다',
 'The Android tool command is empty.': 'Android 도구 명령이 비어 있습니다',
 'The Babel CDN runtime is required.': 'Babel CDN 런타임이 필요합니다',
 'The Google Build Tools archive is missing required files: ': 'Google Build Tools 아카이브에 필요한 파일이 '
                                                               '없습니다: ',
 'The HTML exceeds 30MB.': 'HTML이 30MB를 초과합니다',
 'The HTML input exceeds 30MB.': 'HTML 입력이 30MB를 초과합니다',
 'The JRE archive symbolic link points outside the installation folder: ': 'JRE 아카이브 심볼릭 링크가 설치 폴더 '
                                                                           '밖을 가리킵니다: ',
 'The JSON request must be an object.': 'JSON 요청은 객체여야 합니다',
 'The JSX runtime is required.': 'JSX 런타임이 필요합니다',
 'The PKCS#12 key generation differs from the state: ': 'PKCS#12 키 세대가 state와 다릅니다: ',
 'The PKCS#12 private key and the certificate public key do not match.': 'PKCS#12 개인 키와 인증서 공개 키가 '
                                                                         '일치하지 않습니다',
 'The RES_TABLE_TYPE header or total size is invalid.': 'RES_TABLE_TYPE 헤더 또는 전체 크기가 잘못되었습니다',
 'The React runtime is required.': 'React 런타임이 필요합니다',
 'The ResTable_entry size is invalid.': 'ResTable_entry 크기가 잘못되었습니다',
 'The Res_value size is less than 8.': 'Res_value 크기가 8보다 작습니다',
 'The SHA-256 or size of the template APK differs from that of manifest.json.': '템플릿 APK의 SHA-256 '
                                                                                '또는 크기가 '
                                                                                'manifest.json과 '
                                                                                '다릅니다',
 'The START_ELEMENT header is truncated.': 'START_ELEMENT 헤더가 잘렸습니다',
 'The UI and the preview must use different ports.': 'UI와 프리뷰는 서로 다른 포트를 사용해야 합니다',
 'The UTF-16 length field is truncated.': 'UTF-16 길이 필드가 잘렸습니다',
 'The UTF-16 length of the UTF-8 string does not match.': 'UTF-8 문자열의 UTF-16 길이가 일치하지 않습니다',
 'The UTF-16 string has no terminator word.': 'UTF-16 문자열 종료 단어가 없습니다',
 'The UTF-16 string length is out of range.': 'UTF-16 문자열 길이가 지원 범위를 벗어났습니다',
 'The UTF-8 length field is truncated.': 'UTF-8 길이 필드가 잘렸습니다',
 'The UTF-8 string has no terminator byte.': 'UTF-8 문자열 종료 바이트가 없습니다',
 'The UTF-8 string length is out of range.': 'UTF-8 문자열 길이가 지원 범위를 벗어났습니다',
 'The ZIP EOCD length or archive comment is invalid.': 'ZIP EOCD 길이 또는 아카이브 주석이 잘못되었습니다',
 'The ZIP EOCD record is missing.': 'ZIP EOCD 레코드가 없습니다',
 'The ZIP extra field data is truncated.': 'ZIP extra field 데이터가 잘렸습니다',
 'The ZIP extra field header is truncated.': 'ZIP extra field 헤더가 잘렸습니다',
 'The ZIP extra field is too large.': 'ZIP extra field가 너무 큽니다',
 'The app name must be 1–40 characters without line breaks.': '앱 이름은 줄바꿈 없이 1~40자여야 합니다',
 'The archive path points outside the installation folder: ': '아카이브 경로가 설치 폴더 밖을 가리킵니다: ',
 'The archive symbolic link points outside the installation folder: ': '아카이브 심볼릭 링크가 설치 폴더 밖을 '
                                                                       '가리킵니다: ',
 'The attribute array exceeds the START_ELEMENT chunk boundary.': '속성 배열이 START_ELEMENT 청크 경계를 '
                                                                  '벗어났습니다',
 'The build tools are installed. You can now create an APK.': '빌드 도구 설치가 끝났습니다. 이제 APK를 만들 수 있습니다.',
 'The central directory extends beyond the EOCD.': '중앙 디렉터리가 EOCD를 벗어납니다',
 'The central directory name/extra/comment is truncated.': '중앙 디렉터리 이름/extra/comment가 잘렸습니다',
 'The central directory record is truncated.': '중앙 디렉터리 레코드가 잘렸습니다',
 'The central directory signature is invalid.': '중앙 디렉터리 시그니처가 잘못되었습니다',
 'The central directory size differs from the entry total.': '중앙 디렉터리 크기가 엔트리 합계와 다릅니다',
 'The certSha256 and PKCS#12 certificates of the state are different: ': 'state의 certSha256과 '
                                                                         'PKCS#12 인증서가 다릅니다: ',
 'The certSha256 value of the state is incorrect: ': 'state의 certSha256 값이 올바르지 않습니다: ',
 'The certificate CN does not match the package name.': '인증서 CN이 패키지명과 일치하지 않습니다',
 'The certificate public key is not P-256': '인증서 공개 키가 P-256이 아닙니다',
 'The certificate serial does not match the value calculated from the package name.': '인증서 serial이 '
                                                                                      '패키지명에서 계산한 '
                                                                                      '값과 일치하지 '
                                                                                      '않습니다',
 "The certificate's BasicConstraints do not match the ca=False contract.": '인증서 BasicConstraints가 '
                                                                           'ca=False 계약과 일치하지 않습니다',
 "The certificate's notAfter does not match the contract value.": '인증서 notAfter가 계약값과 일치하지 않습니다',
 "The certificate's notBefore does not match the contract value.": '인증서 notBefore가 계약값과 일치하지 않습니다',
 'The check for updates to existing apps has been canceled.': '기존 앱 업데이트 확인이 취소됐습니다',
 'The chunk end does not match the document length.': '청크 끝 위치가 문서 길이와 다릅니다',
 'The chunk header is truncated.': '청크 헤더가 잘렸습니다',
 'The download address is not an official source: ': '다운로드 주소가 공식 출처가 아닙니다: ',
 'The download file is empty: ': '다운로드 파일이 비어 있습니다: ',
 'The emoji must be 1–2 grapheme clusters.': '이모지는 1~2 grapheme cluster여야 합니다',
 'The existing installation cannot be updated. Recover the key or explicitly rotate it with c2a state --rotate-key.': '기존 '
                                                                                                                      '설치본을 '
                                                                                                                      '업데이트할 '
                                                                                                                      '수 '
                                                                                                                      '없습니다. '
                                                                                                                      '키를 '
                                                                                                                      '복구하거나 '
                                                                                                                      'c2a '
                                                                                                                      'state '
                                                                                                                      '--rotate-key로 '
                                                                                                                      '명시적으로 '
                                                                                                                      '회전하세요',
 'The existing tool will be retained. Please run the c2a setup again.': '기존 도구는 보존됩니다. c2a setup을 '
                                                                        '다시 실행해 주세요',
 'The existing versionCode value is incorrect: ': '기존 versionCode 값이 올바르지 않습니다: ',
 'The extended UTF-16 length field is truncated.': '확장 UTF-16 길이 필드가 잘렸습니다',
 'The file chunk type is not RES_XML_TYPE.': '파일 청크 유형이 RES_XML_TYPE이 아닙니다',
 'The file header size differs from the actual length.': '파일 헤더 크기가 실제 길이와 다릅니다',
 'The file is not a supported icon format.': '아이콘 파일 형식이 아닙니다',
 'The file is not an HTML file.': 'HTML 파일 형식이 아닙니다',
 'The final APK is missing 15 icons.': '최종 APK에 아이콘 15개가 모두 없습니다',
 'The final APK manifest has no boolean allowBackup value.': '최종 APK 매니페스트에 boolean allowBackup 값이 '
                                                             '없습니다',
 'The final APK resources.arsc is not STORED.': '최종 APK resources.arsc가 STORED가 아닙니다',
 'The following are the original permissions and build information read from the APK. After the APK is built, they are replaced with the actual values for that build.': '아래는 '
                                                                                                                                                                         'APK에서 '
                                                                                                                                                                         '읽은 '
                                                                                                                                                                         '원본 '
                                                                                                                                                                         '권한과 '
                                                                                                                                                                         '빌드 '
                                                                                                                                                                         '정보입니다. '
                                                                                                                                                                         'APK를 '
                                                                                                                                                                         '만든 '
                                                                                                                                                                         '뒤에는 '
                                                                                                                                                                         '해당 '
                                                                                                                                                                         '빌드의 '
                                                                                                                                                                         '실제 '
                                                                                                                                                                         '값으로 '
                                                                                                                                                                         '바뀝니다.',
 'The font did not draw the emoji.': '폰트가 이모지를 그리지 않았습니다',
 'The generated APK exceeds the size limit: ': '산출 APK가 크기 제한을 초과했습니다: ',
 'The global string pool is missing.': '전역 문자열 풀이 없습니다',
 'The glyph must be 1–2 characters.': '글리프는 1~2자여야 합니다',
 'The icon file exceeds 8MB.': '아이콘 파일이 8MB를 초과합니다',
 'The icon input exceeds 8MB.': '아이콘 입력이 8MB를 초과합니다',
 'The icon resource path differs from the template contract: ': '아이콘 리소스 경로가 템플릿 계약과 다릅니다: ',
 'The image dimensions are empty.': '이미지 크기가 비었습니다',
 'The job exceeded 120 seconds, so the worker process was terminated.': '작업이 120초를 초과해 워커 프로세스를 '
                                                                        '종료했습니다',
 'The job queue is full (maximum {self.max_jobs} jobs).': '작업 대기열이 가득 찼습니다 (최대 {self.max_jobs}건)',
 'The job server is shutting down.': '작업 서버가 종료 중입니다',
 'The job was stopped because the server shut down.': '서버 종료로 작업을 중단했습니다',
 'The keyGeneration value of the state is incorrect: ': 'state의 keyGeneration 값이 올바르지 않습니다: ',
 'The list of ZIP entries in the template APK differs from manifest.json.': '템플릿 APK의 ZIP 엔트리 목록이 '
                                                                            'manifest.json과 다릅니다',
 'The manifest.json entries are incorrect.': 'manifest.json entries 항목이 올바르지 않습니다',
 'The master key must be exactly 32 bytes.': 'master key는 정확히 32바이트여야 합니다',
 'The master.key size is not 32 bytes.': 'master.key 크기가 32바이트가 아닙니다',
 'The official Adoptium metadata response could not be verified.': 'Adoptium 공식 메타데이터 응답을 확인하지 '
                                                                   '못했습니다',
 'The only currently supported --refactor value is none': '현재 지원하는 --refactor 값은 none뿐입니다',
 'The options JSON is invalid.': 'options JSON이 올바르지 않습니다',
 'The output APK exceeds 20MB: {apk_bytes} bytes': '산출 APK가 20MB를 초과합니다: {apk_bytes} bytes',
 'The package child-chunk boundary is invalid.': '패키지 하위 청크 경계가 잘못되었습니다',
 'The package child-chunk header is truncated.': '패키지 하위 청크 헤더가 잘렸습니다',
 'The package header is too short.': '패키지 헤더가 너무 짧습니다',
 'The package must be app.c2a. + 10 characters ([a-z][a-z0-9]{9})': '패키지는 app.c2a. + '
                                                                    '10자([a-z][a-z0-9]{9})여야 합니다',
 'The package salt must be a 4-digit hexadecimal number.': '패키지 salt는 4자리 16진수여야 합니다',
 'The package, version, and signing fingerprint will be shown after the APK is created.': 'APK 생성 '
                                                                                          '후 '
                                                                                          '패키지·버전·서명 '
                                                                                          '지문이 '
                                                                                          '표시됩니다.',
 'The package/versionCode/versionName of the APK after signing differs from the request.': '서명 후 '
                                                                                           'APK의 '
                                                                                           'package/versionCode/versionName이 '
                                                                                           '요청과 '
                                                                                           '다릅니다',
 'The port must be in the range of 1–65535.': '포트는 1~65535 범위여야 합니다',
 'The preview port must be 1–65535 or 0 (ephemeral port).': '프리뷰 포트는 1~65535 또는 0(임시 포트)이어야 합니다',
 'The rendering result is empty.': '렌더링 결과가 비었습니다',
 'The request format is not supported.': '지원하지 않는 요청 형식입니다',
 'The required tools are already available, so the download was skipped.': '필요한 도구를 이미 사용할 수 있어 '
                                                                           '다운로드를 건너뛰었습니다.',
 'The resource table header size is invalid.': '리소스 테이블 헤더 크기가 잘못되었습니다',
 'The sha256 value in manifest.json is incorrect.': 'manifest.json의 sha256 값이 올바르지 않습니다',
 'The signed output must differ from the input APK.': '서명 출력은 입력 APK와 다른 파일이어야 합니다',
 'The signing APK certificate SHA-256 differs from the one in the stored PKCS#12 certificate.': '서명 '
                                                                                                'APK '
                                                                                                '인증서 '
                                                                                                'SHA-256이 '
                                                                                                '저장된 '
                                                                                                'PKCS#12 '
                                                                                                '인증서와 '
                                                                                                '다릅니다',
 'The signing alias, password, or minSdk setting is invalid.': '서명 alias, 비밀번호 또는 minSdk 설정이 올바르지 '
                                                               '않습니다',
 'The state value must be a JSON object.': 'state 값은 JSON 객체여야 합니다',
 'The stored certificate is missing: ': '저장된 인증서가 사라졌습니다: ',
 'The string length is truncated.': '문자열 길이가 잘렸습니다',
 'The string offset is outside the data area.': '문자열 오프셋이 데이터 영역을 벗어났습니다',
 'The string-data boundary is invalid.': '문자열 데이터 경계가 잘못되었습니다',
 'The string-pool chunk header is invalid.': '문자열 풀 청크 헤더가 잘못되었습니다',
 'The string-pool offset array is out of range.': '문자열 풀 오프셋 배열이 범위를 벗어났습니다',
 'The string-pool size/header length is invalid.': '문자열 풀 크기/헤더 길이가 잘못되었습니다',
 'The template APK contains an APK v2/v3 signature block.': '템플릿 APK에 APK v2/v3 서명 블록이 있습니다',
 'The template entry contracts are different: ': '템플릿 엔트리 계약이 다릅니다: ',
 'The template is missing a P1 required entry or 15 icon paths.': '템플릿에 P1 필수 엔트리 또는 15개 아이콘 경로가 '
                                                                  '없습니다',
 'The template resources.arsc is not STORED.': '템플릿 resources.arsc가 STORED가 아닙니다',
 'The top-level chunk does not match the file size.': '최상위 청크가 파일 크기와 일치하지 않습니다',
 'The top-level import map value must be an object.': 'import map 최상위 값은 object여야 합니다',
 'The total ZIP extra field length exceeds 65535 bytes.': 'ZIP extra field 총 길이가 65535바이트를 초과합니다',
 'The transpilation output contains a closing </script> tag.': '트랜스파일 결과에 닫는 </script 태그가 포함됨',
 'The type entry offset array exceeds the chunk boundary.': 'type 엔트리 오프셋 배열이 청크 경계를 벗어납니다',
 'The type/key string-pool exceeds the package boundary.': 'type/key string-pool이 패키지 경계를 벗어납니다',
 'The type/key string-pool offset exceeds the package boundary.': 'type/key string-pool 오프셋이 패키지 '
                                                                  '경계를 벗어납니다',
 'The typedValue size is less than 8.': 'typedValue 크기가 8보다 작습니다',
 'The versionCode is the previous value (': 'versionCode는 이전 값(',
 'The warning was promoted to an error in strict mode.': 'strict 모드에서 경고가 오류로 승격됐습니다',
 "The worker process exited unexpectedly (exit={result.get('exitcode')}).": '워커 프로세스가 비정상 종료됐습니다 '
                                                                            "(exit={result.get('exitcode')})",
 'The working directory already exists: ': '작업 디렉터리가 이미 있습니다: ',
 'There are no Android tool files to install: ': '설치할 Android 도구 파일이 없습니다: ',
 'There are no official Temurin JRE 17 assets in the Adoptium metadata.': 'Adoptium 메타데이터에 공식 '
                                                                          'Temurin JRE 17 자산이 없습니다',
 'There are not 15 icon resources: ': '아이콘 리소스가 15개가 아닙니다: ',
 'There are unauthorized permissions for  (exceeded=0x': '에 허용되지 않은 권한이 있습니다 (초과=0x',
 'There is a drive path in the archive: ': '아카이브에 드라이브 경로가 있습니다: ',
 'There is an error-level warning.': '오류 수준 경고가 있습니다',
 'There is an unsafe path in the archive: ': '아카이브에 안전하지 않은 경로가 있습니다: ',
 'There is no <head> for inserting the React ESM import.': 'React ESM 심을 넣을 <head>가 없습니다',
 'There is no <head> for inserting the React runtime.': 'React 런타임을 넣을 <head>가 없습니다',
 'There is no saved package status.': '저장된 패키지 상태가 없습니다.',
 'This app connects to the internet to display web pages. On Android 9 and earlier, it may request storage permission when saving files downloaded from the internet. File saving and sharing take place on screens provided by Android.': '이 '
                                                                                                                                                                                                                                           '앱은 '
                                                                                                                                                                                                                                           '웹 '
                                                                                                                                                                                                                                           '페이지를 '
                                                                                                                                                                                                                                           '보여주기 '
                                                                                                                                                                                                                                           '위해 '
                                                                                                                                                                                                                                           '인터넷에 '
                                                                                                                                                                                                                                           '연결합니다. '
                                                                                                                                                                                                                                           'Android '
                                                                                                                                                                                                                                           '9 '
                                                                                                                                                                                                                                           '이하 '
                                                                                                                                                                                                                                           '기기에서 '
                                                                                                                                                                                                                                           '인터넷으로 '
                                                                                                                                                                                                                                           '받은 '
                                                                                                                                                                                                                                           '파일을 '
                                                                                                                                                                                                                                           '저장할 '
                                                                                                                                                                                                                                           '때 '
                                                                                                                                                                                                                                           '저장 '
                                                                                                                                                                                                                                           '권한을 '
                                                                                                                                                                                                                                           '요청할 '
                                                                                                                                                                                                                                           '수 '
                                                                                                                                                                                                                                           '있습니다. '
                                                                                                                                                                                                                                           '파일 '
                                                                                                                                                                                                                                           '저장과 '
                                                                                                                                                                                                                                           '공유는 '
                                                                                                                                                                                                                                           'Android가 '
                                                                                                                                                                                                                                           '안내하는 '
                                                                                                                                                                                                                                           '화면에서 '
                                                                                                                                                                                                                                           '진행됩니다.',
 'This command is not supported.': '지원하지 않는 명령입니다',
 'This is a template with signature marks: ': '서명 흔적이 있는 템플릿입니다: ',
 "This is an illustrative diagram created for documentation. Turn on “Allow from this source” only for the app that opened the APK (for example, Chrome), and follow your device's instructions for the actual menu names.": '자체 '
                                                                                                                                                                                                                             '제작 '
                                                                                                                                                                                                                             '설명용 '
                                                                                                                                                                                                                             '도식입니다. '
                                                                                                                                                                                                                             'APK를 '
                                                                                                                                                                                                                             '연 '
                                                                                                                                                                                                                             '앱(예: '
                                                                                                                                                                                                                             'Chrome)에만 '
                                                                                                                                                                                                                             '“이 '
                                                                                                                                                                                                                             '출처 '
                                                                                                                                                                                                                             'Allow”을 '
                                                                                                                                                                                                                             '켜고, '
                                                                                                                                                                                                                             '실제 '
                                                                                                                                                                                                                             '메뉴명은 '
                                                                                                                                                                                                                             '기기 '
                                                                                                                                                                                                                             '안내를 '
                                                                                                                                                                                                                             '따르세요.',
 'This is an illustrative diagram created for documentation. Verify the source and APK, then choose whether to install it yourself. c2a does not disable warnings or automatically approve installation.': '자체 '
                                                                                                                                                                                                           '제작 '
                                                                                                                                                                                                           '설명용 '
                                                                                                                                                                                                           '도식입니다. '
                                                                                                                                                                                                           '출처와 '
                                                                                                                                                                                                           'APK를 '
                                                                                                                                                                                                           '확인한 '
                                                                                                                                                                                                           '뒤 '
                                                                                                                                                                                                           '설치 '
                                                                                                                                                                                                           '여부를 '
                                                                                                                                                                                                           '직접 '
                                                                                                                                                                                                           '선택합니다. '
                                                                                                                                                                                                           'c2a는 '
                                                                                                                                                                                                           '경고를 '
                                                                                                                                                                                                           '끄거나 '
                                                                                                                                                                                                           '설치를 '
                                                                                                                                                                                                           'Automatic '
                                                                                                                                                                                                           '승인하지 '
                                                                                                                                                                                                           '않습니다.',
 'Title : ': '제목: ',
 'To connect from another device, run c2a serve --host 0.0.0.0 --port {port} in a terminal.': '다른 '
                                                                                              '기기에서도 '
                                                                                              '접속하려면 '
                                                                                              '터미널에서 '
                                                                                              'c2a '
                                                                                              'serve '
                                                                                              '--host '
                                                                                              '0.0.0.0 '
                                                                                              '--port '
                                                                                              '{port}로 '
                                                                                              '실행하세요.',
 'Total JSX transformation time exceeded 15 seconds.': '전체 JSX 변환 시간이 15초를 초과했습니다',
 'Try again shortly.': '잠시 후 다시 시도하세요',
 'Unable to parse version: ': '버전을 해석할 수 없습니다: ',
 'Unmapped bare import: ': '매핑되지 않은 bare import: ',
 'Unsupported JRE archive item: ': '지원하지 않는 JRE 아카이브 항목입니다: ',
 'Unsupported Temurin JRE compressed format: ': '지원하지 않는 Temurin JRE 압축 형식입니다: ',
 'Unsupported installation architecture: ': '지원하지 않는 설치 아키텍처입니다: ',
 'Unsupported installation platform: ': '지원하지 않는 설치 플랫폼입니다: ',
 "Unsupported options: {', '.join(sorted(unexpected))}": "지원하지 않는 옵션: {', "
                                                         "'.join(sorted(unexpected))}",
 'Update (package=': '을 업데이트합니다 (package=',
 'Update . To continue, enter the package name. ': '을 업데이트합니다. 계속하려면 패키지명 ',
 'Update to existing app: ': '기존 앱 업데이트: ',
 'Use': '를 사용합니다',
 'Use --emoji or another --glyph instead.': '--emoji 또는 다른 --glyph로 대체하세요',
 'Use --engine c until P1-6 is complete': 'P1-6이 끝날 때까지 --engine c를 사용하세요',
 'Use --glyph instead.': '--glyph로 대체하세요',
 'Use --react inject or --react esm.': '--react inject 또는 --react esm을 사용하세요',
 'Use --react-version 18.3.1.': '--react-version 18.3.1을 사용하세요',
 'Use --refactor none': '--refactor none을 사용하세요',
 'Use a 32-bit integer of at least 1.': '1 이상의 32-bit 정수를 사용하세요',
 'Use app.c2a. + 10 lowercase letters or digits (starting with a lowercase letter).': 'app.c2a. + '
                                                                                      '소문자 또는 숫자 '
                                                                                      '10자(첫 글자는 '
                                                                                      '소문자)를 사용하세요',
 'Use c2a state --forget to clear the state or recover the key store.': 'c2a state --forget으로 상태를 '
                                                                        '정리하거나 키 저장소를 복구하세요',
 'Use esbuild transformation or fix the JSX.': 'esbuild 변환을 사용하거나 JSX를 수정하세요',
 'Use portrait, landscape, or unspecified.': 'portrait, landscape 또는 unspecified를 사용하세요',
 'Use the #RRGGBB format': '#RRGGBB 형식을 사용하세요',
 'Use true or false.': 'true 또는 false를 사용하세요',
 'Used to load web pages and online resources.': '웹 페이지와 온라인 자료를 불러오는 데 사용합니다.',
 'Verify the certificate hash in the status file': '상태 파일의 인증서 해시를 확인하세요',
 'Version': '버전',
 'Warning ': '경고 ',
 'Warning (1/3): The 0.0.0.0 binding receives requests from all network interfaces.': '경고(1/3): '
                                                                                      '0.0.0.0 '
                                                                                      '바인딩은 모든 '
                                                                                      '네트워크 '
                                                                                      '인터페이스에서 요청을 '
                                                                                      '받습니다.',
 'Warning (2/3): Other devices on the same Wi-Fi/LAN may also connect.': '경고(2/3): 같은 Wi-Fi/LAN의 '
                                                                         '다른 기기도 접속할 수 있습니다.',
 'Warning (3/3): Do not share the token URL, and shut down the server when you are done using it.': '경고(3/3): '
                                                                                                    '토큰 '
                                                                                                    'URL을 '
                                                                                                    '공유하지 '
                                                                                                    '말고 '
                                                                                                    '사용이 '
                                                                                                    '끝나면 '
                                                                                                    '서버를 '
                                                                                                    '종료하세요.',
 'Warning: ': '경고: ',
 'Warning: with icacls ': '경고: icacls로 ',
 'When installation finishes, tap Open to launch the app.': '설치가 끝나면 열기를 눌러 앱을 시작합니다.',
 "When the download finishes, open the file from the notification or Chrome's downloads list and tap Install.": '다운로드가 '
                                                                                                                '끝나면 '
                                                                                                                '알림이나 '
                                                                                                                'Chrome의 '
                                                                                                                '다운로드 '
                                                                                                                '목록에서 '
                                                                                                                '파일을 '
                                                                                                                '열고 '
                                                                                                                '설치를 '
                                                                                                                '누릅니다.',
 'Windows batch arguments cannot contain double quotes.': 'Windows batch 인자에는 큰따옴표를 사용할 수 없습니다',
 'Windows batch execution requires an isolated environment.': 'Windows batch 실행에는 격리된 환경 변수가 필요합니다',
 'Worker process error: {exc}': '워커 프로세스 오류: {exc}',
 'You already have the necessary Android build tools and Java 17.': '필요한 Android 빌드 도구와 Java 17을 '
                                                                    '이미 사용할 수 있습니다.',
 'You do not have the required read/write permission for  (missing=0x': '에 필수 읽기/쓰기 권한이 없습니다 '
                                                                        '(누락=0x',
 'You may see an “Unscanned app” or installation check warning. Verify the source and APK yourself and choose whether to proceed. c2a does not disable warnings or automatically approve installation.': '“검사받지 '
                                                                                                                                                                                                         '않은 '
                                                                                                                                                                                                         '앱” '
                                                                                                                                                                                                         '또는 '
                                                                                                                                                                                                         '설치 '
                                                                                                                                                                                                         '검사 '
                                                                                                                                                                                                         '경고가 '
                                                                                                                                                                                                         '표시될 '
                                                                                                                                                                                                         '수 '
                                                                                                                                                                                                         '있습니다. '
                                                                                                                                                                                                         '출처와 '
                                                                                                                                                                                                         'APK를 '
                                                                                                                                                                                                         '신뢰하는지는 '
                                                                                                                                                                                                         '사용자가 '
                                                                                                                                                                                                         '확인하고 '
                                                                                                                                                                                                         '직접 '
                                                                                                                                                                                                         '선택합니다. '
                                                                                                                                                                                                         'c2a는 '
                                                                                                                                                                                                         '경고를 '
                                                                                                                                                                                                         '끄거나 '
                                                                                                                                                                                                         '설치 '
                                                                                                                                                                                                         '확인을 '
                                                                                                                                                                                                         'Automatic '
                                                                                                                                                                                                         '승인하지 '
                                                                                                                                                                                                         '않습니다.',
 'ZIP entry replacement data must be bytes.': 'ZIP 엔트리 교체 데이터는 bytes여야 합니다',
 'ZIP64 archives are not supported.': 'ZIP64 아카이브는 지원하지 않습니다',
 'ZIP64 or split ZIP entries are not supported.': 'ZIP64 또는 분할 ZIP 엔트리는 지원하지 않습니다',
 'Zoom': '확대/축소',
 'aapt2 dump badging has no package/version entries.': 'aapt2 dump badging에 package/version 항목이 '
                                                       '없습니다',
 'adb install -r <file>': 'adb install -r <파일>',
 'align must be a power of 2.': 'align은 2의 거듭제곱이어야 합니다',
 'allowBackup must be a bool.': 'allowBackup은 bool이어야 합니다',
 'apksigner v2/v3 verification; certSha256=': 'apksigner v2/v3 확인; certSha256=',
 'bool cannot be used as a color value.': 'bool은 색상 값으로 사용할 수 없습니다',
 'c2a_config.json exceeds 4KB.': 'c2a_config.json이 4KB를 초과했습니다',
 'esbuild executable not found; falling back to the Babel runtime.': 'esbuild 실행 파일을 찾지 못해 Babel '
                                                                     '런타임으로 폴백합니다',
 'fit must be one of fullbleed, safe, or contain.': 'fit은 fullbleed, safe, contain 중 하나여야 합니다',
 'import map imports must be an object.': 'import map imports는 object여야 합니다',
 'import map scopes must be an object.': 'import map scopes는 object여야 합니다',
 'is being used for ': '에 사용 중이며 ',
 'max_fraction must be greater than 0 and at most 1.': 'max_fraction은 0 초과 1 이하이어야 합니다',
 'not found.': '을(를) 찾을 수 없습니다',
 'overwrites it with a different name. Non-interactive execution requires --yes': '을 다른 이름으로 '
                                                                                  '덮어씁니다. 비대화형 '
                                                                                  '실행에는 --yes가 '
                                                                                  '필요합니다',
 'read failed ': '읽기 실패: ',
 'relative reference ': '상대 참조: ',
 'resources.arsc must be STORED.': 'resources.arsc는 STORED여야 합니다',
 'select_scope must be an array of strings.': 'select_scope는 문자열 배열이어야 합니다',
 'sparse/offset16 color chunks are not supported.': 'sparse/offset16 color 청크는 지원하지 않습니다',
 'versionCode is outside the 32-bit range: ': 'versionCode가 32-bit 범위를 벗어났습니다: ',
 'versionName must be a non-empty string.': 'versionName은 비어 있지 않은 문자열이어야 합니다',
 'zipalign -p -f 4 and -c -v 4 passed': 'zipalign -p -f 4 및 -c -v 4 통과',
 'zipalign -p -f 4 failed: ': 'zipalign -p -f 4 실패: ',
 '{size} {mode} frame · iframe CSS viewport {size}px · displays HTML isolated on a separate origin. Only HTTPS CDNs are allowed.': '{size} {mode} 모드 프레임 · iframe CSS 뷰포트 {size}px · 별도 출처에서 격리된 HTML을 표시합니다. HTTPS CDN만 허용됩니다.',
 '10-inch tablet · standard · 800×1280': '10인치 태블릿 · 표준 · 800×1280',
 'Galaxy Tab S4 · 712×1138': '갤럭시 탭 S4 · 712×1138',
 'Galaxy Tab S9 · 640×1024': '갤럭시 탭 S9 · 640×1024',
}
EN.update({key: key for key in ('The APK to verify does not exist: {path}', 'apksigner verification failed: {output}', 'APK signature schemes do not meet requirements (v2={v2}, v3={v3})', 'aapt2 dump badging failed: {output}', 'The APK to sign does not exist: {source}', 'PKCS#12 keystore does not exist: {key}', 'apksigner signing failed: {detail}', 'The APK to check alignment does not exist: {path}', 'zipalign alignment validation failed: {output}', 'Could not execute Android tool: {candidate}', 'Android tool not found: {name}', 'Execution failed for Android tool {tool}: {exc}', 'Color must use #RRGGBB format: {value}', 'Image is too large: {width}×{height}', 'Could not decode the icon image: {exc}', 'Could not read DejaVuSans-Bold.ttf: {exc}', 'Upscaled the original image ({width}×{height}px) to icon size', 'Expected 15 icon files, found {count}', 'Font file not found: {name}', 'Glyph rendering failed: {text} ({exc})', 'Glyph rendering failed: {text}', 'Emoji rendering failed: {text} ({detail})', 'Could not process resources.arsc: {message}', 'Invalid ARGB color: {color}', 'Color must be #RRGGBB, #AARRGGBB, or a 32-bit integer: {color}', 'Invalid chunk boundary: 0x{kind:04x}', 'Truncated binary structure: {exc}', 'Unsupported JSX mode: {mode}', 'JSX transformation failed: {detail}', 'The P1-2 patch orchestrator could not be found: {path}', 'Existing import map JSON could not be parsed: {invalid_error}', 'APK metadata aapt2 dump badging failed: {output}', 'The binary manifest could not be parsed: {message}', 'UTF-16 surrogate error: {exc}', 'UTF-16 string decoding error: {exc}', 'Invalid string index: {index}', 'Expected exactly one string pool, found {count}', 'Attribute {element}.{name} is not a string', 'Attribute {element}.{name} typedValue is not a string', 'Attribute {element}.{name} has no string index', 'Fixed-length string byte length mismatch: {actual} != {expected}', 'Attribute {element}.{name} has an unexpected typedValue type', 'Manifest is missing attribute {element}.{namespace}{name}', 'Unsupported screen orientation: {orientation}', 'Invalid package format: {package}', 'Invalid versionCode: {version_code}', 'Existing installations cannot be updated.', 'Malformed deflate payload: {exc}', 'Unsupported ZIP compression method {method}: {name}', 'Could not read APK ZIP: {exc}', 'Invalid ZIP filename: {exc}', 'Duplicate ZIP entry name: {name}', 'Invalid local file header offset: {name}', 'Invalid local file header signature: {name}', 'Central and local header attributes differ: {name}', 'Local payload overlaps the central directory: {name}', 'Central and local filenames differ: {name}', 'Local/central sizes or CRC differ without a data descriptor: {name}', 'Template ZIP entry is missing: {name}', 'Template ZIP entry to replace is missing: {name}', 'ZIP entry is not in the P1-4 fixed replacement list: {name}', 'Unsupported ZIP replacement compression method: {method}', 'Local extra field is too large: {name}', 'Could not rewrite APK ZIP: {exc}', 'Overlapping HTML patch ranges: {start}:{end}', 'Warning {code}: fix this warning.', 'Unsupported React mode: {react}', 'Unsupported safe mode: {safe}', 'Unsupported zoom mode: {zoom}', 'Unsupported selectable mode: {selectable}', 'Unsupported React UMD version: {react_version}', 'Injected the React {version} UMD runtime', 'Warning: {name} ACL mask 0x{mask:08x} is missing required read/write permissions (missing=0x{missing_mask:08x}).', 'Warning: {name} ACL mask 0x{mask:08x} contains permissions that are not allowed (extra=0x{unexpected_mask:08x}{detail}).', 'Warning: failed to free the SID string for {name}: GetLastError={error}', 'Warning: failed to free the security descriptor for {name}: GetLastError={error}', 'Warning: icacls could not restrict access to {name}: returncode={returncode}, stderr={stderr}', 'The signing certificate was rotated. Existing installations cannot be updated.')})
KO.update({'The APK to verify does not exist: {path}': '검증할 APK가 없습니다: {path}', 'apksigner verification failed: {output}': 'apksigner 검증에 실패했습니다: {output}', 'APK signature schemes do not meet requirements (v2={v2}, v3={v3})': 'APK 서명 방식이 요구 조건을 충족하지 않습니다(v2={v2}, v3={v3}).', 'aapt2 dump badging failed: {output}': 'aapt2 dump badging에 실패했습니다: {output}', 'The APK to sign does not exist: {source}': '서명할 APK가 없습니다: {source}', 'PKCS#12 keystore does not exist: {key}': 'PKCS#12 키 저장소가 없습니다: {key}', 'apksigner signing failed: {detail}': 'apksigner 서명에 실패했습니다: {detail}', 'The APK to check alignment does not exist: {path}': '정렬 검증 대상 APK가 없습니다: {path}', 'zipalign alignment validation failed: {output}': 'zipalign 정렬 검증에 실패했습니다: {output}', 'Could not execute Android tool: {candidate}': 'Android 도구를 실행할 수 없습니다: {candidate}', 'Android tool not found: {name}': 'Android 도구를 찾을 수 없습니다: {name}', 'Execution failed for Android tool {tool}: {exc}': 'Android 도구 실행에 실패했습니다({tool}): {exc}', 'Color must use #RRGGBB format: {value}': '색상은 #RRGGBB 형식이어야 합니다: {value}', 'Image is too large: {width}×{height}': '이미지가 너무 큽니다: {width}×{height}', 'Could not decode the icon image: {exc}': '아이콘 이미지를 디코딩하지 못했습니다: {exc}', 'Could not read DejaVuSans-Bold.ttf: {exc}': 'DejaVuSans-Bold.ttf 글꼴을 읽을 수 없습니다: {exc}', 'Upscaled the original image ({width}×{height}px) to icon size': '원본 이미지({width}×{height}px)를 아이콘 크기로 확대했습니다', 'Expected 15 icon files, found {count}': '아이콘 파일은 15개여야 하지만 {count}개를 찾았습니다', 'Font file not found: {name}': '글꼴 파일을 찾을 수 없습니다: {name}', 'Glyph rendering failed: {text} ({exc})': '글리프 렌더링에 실패했습니다: {text} ({exc})', 'Glyph rendering failed: {text}': '글리프 렌더링에 실패했습니다: {text}', 'Emoji rendering failed: {text} ({detail})': '이모지 렌더링에 실패했습니다: {text} ({detail})', 'Could not process resources.arsc: {message}': 'resources.arsc를 처리할 수 없습니다: {message}', 'Invalid ARGB color: {color}': '잘못된 ARGB 색상입니다: {color}', 'Color must be #RRGGBB, #AARRGGBB, or a 32-bit integer: {color}': '색상은 #RRGGBB, #AARRGGBB 또는 32비트 정수여야 합니다: {color}', 'Invalid chunk boundary: 0x{kind:04x}': '청크 경계가 잘못되었습니다: 0x{kind:04x}', 'Truncated binary structure: {exc}': '바이너리 구조가 잘렸습니다: {exc}', 'Unsupported JSX mode: {mode}': '지원하지 않는 JSX 모드입니다: {mode}', 'JSX transformation failed: {detail}': 'JSX 변환에 실패했습니다: {detail}', 'The P1-2 patch orchestrator could not be found: {path}': 'P1-2 패치 오케스트레이터를 찾을 수 없습니다: {path}', 'Existing import map JSON could not be parsed: {invalid_error}': '기존 import map JSON을 해석하지 못했습니다: {invalid_error}', 'APK metadata aapt2 dump badging failed: {output}': 'APK 메타데이터 aapt2 dump badging에 실패했습니다: {output}', 'The binary manifest could not be parsed: {message}': '바이너리 매니페스트를 해석할 수 없습니다: {message}', 'UTF-16 surrogate error: {exc}': 'UTF-16 서로게이트 오류: {exc}', 'UTF-16 string decoding error: {exc}': 'UTF-16 문자열 디코딩 오류: {exc}', 'Invalid string index: {index}': '문자열 인덱스가 잘못되었습니다: {index}', 'Expected exactly one string pool, found {count}': '문자열 풀은 하나여야 하지만 {count}개입니다', 'Attribute {element}.{name} is not a string': '속성 {element}.{name}의 값이 문자열이 아닙니다', 'Attribute {element}.{name} typedValue is not a string': '속성 {element}.{name}의 typedValue가 문자열이 아닙니다', 'Attribute {element}.{name} has no string index': '속성 {element}.{name}에 문자열 인덱스가 없습니다', 'Fixed-length string byte length mismatch: {actual} != {expected}': '고정 길이 문자열의 바이트 길이가 일치하지 않습니다: {actual} != {expected}', 'Attribute {element}.{name} has an unexpected typedValue type': '속성 {element}.{name}의 typedValue 유형이 예상과 다릅니다', 'Manifest is missing attribute {element}.{namespace}{name}': '매니페스트에 {element}.{namespace}{name} 속성이 없습니다', 'Unsupported screen orientation: {orientation}': '지원하지 않는 화면 방향입니다: {orientation}', 'Invalid package format: {package}': '패키지 형식이 올바르지 않습니다: {package}', 'Invalid versionCode: {version_code}': 'versionCode 값이 올바르지 않습니다: {version_code}', 'Existing installations cannot be updated.': '기존 설치본은 업데이트할 수 없습니다.', 'Malformed deflate payload: {exc}': 'deflate 페이로드가 손상되었습니다: {exc}', 'Unsupported ZIP compression method {method}: {name}': '지원하지 않는 ZIP 압축 방식입니다({method}): {name}', 'Could not read APK ZIP: {exc}': 'APK ZIP을 읽지 못했습니다: {exc}', 'Invalid ZIP filename: {exc}': 'ZIP 파일명이 잘못되었습니다: {exc}', 'Duplicate ZIP entry name: {name}': '중복 ZIP 엔트리 이름입니다: {name}', 'Invalid local file header offset: {name}': '로컬 파일 헤더 오프셋이 잘못되었습니다: {name}', 'Invalid local file header signature: {name}': '로컬 파일 헤더 시그니처가 잘못되었습니다: {name}', 'Central and local header attributes differ: {name}': '중앙 디렉터리와 로컬 헤더의 속성이 다릅니다: {name}', 'Local payload overlaps the central directory: {name}': '로컬 페이로드가 중앙 디렉터리와 겹칩니다: {name}', 'Central and local filenames differ: {name}': '중앙 디렉터리와 로컬 파일명이 다릅니다: {name}', 'Local/central sizes or CRC differ without a data descriptor: {name}': '데이터 디스크립터 없이 로컬/중앙 크기 또는 CRC가 다릅니다: {name}', 'Template ZIP entry is missing: {name}': '템플릿 ZIP 엔트리가 없습니다: {name}', 'Template ZIP entry to replace is missing: {name}': '교체할 템플릿 ZIP 엔트리가 없습니다: {name}', 'ZIP entry is not in the P1-4 fixed replacement list: {name}': 'P1-4 고정 교체 목록에 없는 ZIP 엔트리입니다: {name}', 'Unsupported ZIP replacement compression method: {method}': '지원하지 않는 ZIP 교체 압축 방식입니다: {method}', 'Local extra field is too large: {name}': '로컬 extra field가 너무 큽니다: {name}', 'Could not rewrite APK ZIP: {exc}': 'APK ZIP을 다시 쓰지 못했습니다: {exc}', 'Overlapping HTML patch ranges: {start}:{end}': 'HTML 패치 범위가 겹칩니다: {start}:{end}', 'Warning {code}: fix this warning.': '경고 {code}를 수정하세요.', 'Unsupported React mode: {react}': '지원하지 않는 React 모드입니다: {react}', 'Unsupported safe mode: {safe}': '지원하지 않는 safe 모드입니다: {safe}', 'Unsupported zoom mode: {zoom}': '지원하지 않는 zoom 모드입니다: {zoom}', 'Unsupported selectable mode: {selectable}': '지원하지 않는 selectable 모드입니다: {selectable}', 'Unsupported React UMD version: {react_version}': '지원하지 않는 React UMD 버전입니다: {react_version}', 'Injected the React {version} UMD runtime': 'React {version} UMD 런타임을 삽입했습니다', 'Warning: {name} ACL mask 0x{mask:08x} is missing required read/write permissions (missing=0x{missing_mask:08x}).': '경고: {name} ACL 마스크 0x{mask:08x}에 필수 읽기/쓰기 권한이 없습니다(누락=0x{missing_mask:08x}).', 'Warning: {name} ACL mask 0x{mask:08x} contains permissions that are not allowed (extra=0x{unexpected_mask:08x}{detail}).': '경고: {name} ACL 마스크 0x{mask:08x}에 허용되지 않은 권한이 있습니다(초과=0x{unexpected_mask:08x}{detail}).', 'Warning: failed to free the SID string for {name}: GetLastError={error}': '경고: {name}의 SID 문자열 메모리를 해제하지 못했습니다: GetLastError={error}', 'Warning: failed to free the security descriptor for {name}: GetLastError={error}': '경고: {name}의 보안 설명자 메모리를 해제하지 못했습니다: GetLastError={error}', 'Warning: icacls could not restrict access to {name}: returncode={returncode}, stderr={stderr}': '경고: icacls가 {name} 접근 권한을 제한하지 못했습니다: returncode={returncode}, stderr={stderr}', 'The signing certificate was rotated. Existing installations cannot be updated.': '서명 인증서를 교체했습니다. 기존 설치본은 업데이트할 수 없습니다.'})
for _obsolete_catalog_key in (
    " English message:  message message message message: ",
    "CSS selectorcheck it",
    "Check dog",
    "Prepare the official tool for .",
    "The versionCode is the previous value (",
    "Update (package=",
    " The package has not been installed.",
    ": Status File ",
    " Description",
    " Download",
    " Verified!",
    " of the package ",
    ") must be greater than: ",
    "<buildId>Preserve $C2A_HOME/work/",
    "Circle/Squarecl/Squiggle Preview PNG Path",
    "Name for Package Guidance",
    "PNG/JPEG Launcher Icon Path",
    "Skip confirmation to overwrite in Strict Mode",
    "Allowed CSS Selectors (Repeatable)",
    "Icon/Theme Background Color #RRGGBB",
    "Glyph Foreground Color #RRGGBB",
    "Resolve",
    "Use",
    "Please enter: ",
    "Package name to continue ",
    "Install Location ",
    "Official Archive ",
    "not found.",
    "To connect from another device, run c2a serve --host 0.0.0.0 --port {port} in a terminal.",
    "Warning (1/3): The 0.0.0.0 binding receives requests from all network interfaces.",
    "Warning (2/3): Other devices on the same Wi-Fi/LAN may also connect.",
    "Warning (3/3): Do not share the token URL, and shut down the server when you are done using it.",
):
    EN.pop(_obsolete_catalog_key, None)
    KO.pop(_obsolete_catalog_key, None)

EN.update(
    {
        "Cannot read input using encoding {encoding}.": "Cannot read input using encoding {encoding}.",
        "The {display} package is not installed.": "The {display} package is not installed.",
        "The existing versionCode is invalid: {old}": "The existing versionCode is invalid: {old}",
        "versionCode must be greater than the previous value ({old}): {requested}": "versionCode must be greater than the previous value ({old}): {requested}",
        "versionCode must be greater than the previous value ({old}): {version_code}": "versionCode must be greater than the previous value ({old}): {version_code}",
        "Warning {code}: resolve this warning.": "Warning {code}: resolve this warning.",
        "{count} ZIP entries replaced; resources.arsc=STORED.": "{count} ZIP entries replaced; resources.arsc=STORED.",
        "Official archive {algorithm} verification failed: {actual}": "Official archive {algorithm} verification failed: {actual}",
        "{description} download verified ({algorithm}).": "{description} download verified ({algorithm}).",
        "Preparing official tools for {platform}.": "Preparing official tools for {platform}.",
        "Warning: {name} ACE type is not ACCESS_ALLOWED_ACE: AceType={ace_type}.": "Warning: {name} ACE type is not ACCESS_ALLOWED_ACE: AceType={ace_type}.",
        "Warning: {name} ACE has an inheritance flag: AceFlags=0x{ace_flags}.": "Warning: {name} ACE has an inheritance flag: AceFlags=0x{ace_flags}.",
        "Warning: {name} ACE is too small to contain the SID: AceSize={ace_size}.": "Warning: {name} ACE is too small to contain the SID: AceSize={ace_size}.",
        "Warning: {name} ConvertSidToStringSidW failed: GetLastError={error}.": "Warning: {name} ConvertSidToStringSidW failed: GetLastError={error}.",
        "Warning: {name} ACE SID mismatch: expected={expected}, actual={actual}.": "Warning: {name} ACE SID mismatch: expected={expected}, actual={actual}.",
        "Enter the package name to continue: {pkg} ": "Enter the package name to continue: {pkg} ",
        "{pkg}: Status file {status}.": "{pkg}: Status file {status}.",
        "Install location: {path}": "Install location: {path}",
        "Optional slug used to derive the package name": "Optional slug used to derive the package name",
        "PNG or JPEG launcher icon image": "PNG or JPEG launcher icon image",
        "Icon and theme background color (#RRGGBB)": "Icon and theme background color (#RRGGBB)",
        "Glyph icon foreground color (#RRGGBB)": "Glyph icon foreground color (#RRGGBB)",
        "CSS selector to allow (repeatable)": "CSS selector to allow (repeatable)",
        "Retain intermediate files under $C2A_HOME/work/<buildId>": "Retain intermediate files under $C2A_HOME/work/<buildId>",
        "Skip confirmation prompts": "Skip confirmation prompts",
        "Path to save the circle, square, and squircle icon preview PNG": "Path to save the circle, square, and squircle icon preview PNG",
        "Input exceeds 30 MB ({mb} MB)": "Input exceeds 30 MB ({mb} MB)",
        "{tool} not found.": "{tool} not found.",
        "Actual": "Actual",
        "Google Fonts failure policy": "Google Fonts failure policy",
        "Stop the build": "Stop the build",
        "Warn and use system-font fallback": "Warn and use system-font fallback",
        "Strict stops the build if a Google Font fails. Warn-fallback continues without that font and records a warning. This choice applies only when offline bundling is enabled.": "Strict stops the build if a Google Font fails. Warn-fallback continues without that font and records a warning. This choice applies only when offline bundling is enabled.",
        "Google Fonts licenses vary by family (including OFL, Apache 2.0, and Ubuntu Font Licence). Check the exact family license and preserve required notices before redistribution.": "Google Fonts licenses vary by family (including OFL, Apache 2.0, and Ubuntu Font Licence). Check the exact family license and preserve required notices before redistribution.",
        "Google Fonts could not be bundled; the system font will be used when available.": "Google Fonts could not be bundled; the system font will be used when available.",
        "Opaque HTML/body backgrounds can hide desktop window transparency.": "Opaque HTML/body backgrounds can hide desktop window transparency.",
        "Font failure policy: strict stops the build; warn-fallback continues with a warning.": "Font failure policy: strict stops the build; warn-fallback continues with a warning.",
    }
)
KO.update(
    {
        "Cannot read input using encoding {encoding}.": "{encoding} 인코딩으로 입력을 읽을 수 없습니다.",
        "The {display} package is not installed.": "{display} 패키지가 설치되어 있지 않습니다.",
        "The existing versionCode is invalid: {old}": "기존 versionCode 값이 올바르지 않습니다: {old}",
        "versionCode must be greater than the previous value ({old}): {requested}": "versionCode는 이전 값({old})보다 커야 합니다: {requested}",
        "versionCode must be greater than the previous value ({old}): {version_code}": "versionCode는 이전 값({old})보다 커야 합니다: {version_code}",
        "Warning {code}: resolve this warning.": "경고 {code}를 해결하세요.",
        "{count} ZIP entries replaced; resources.arsc=STORED.": "ZIP 엔트리 {count}개를 교체했습니다. resources.arsc=STORED입니다.",
        "Official archive {algorithm} verification failed: {actual}": "공식 아카이브의 {algorithm} 검증에 실패했습니다: {actual}",
        "{description} download verified ({algorithm}).": "{description} 다운로드 검증을 완료했습니다({algorithm}).",
        "Preparing official tools for {platform}.": "{platform}용 공식 도구를 준비합니다.",
        "Warning: {name} ACE type is not ACCESS_ALLOWED_ACE: AceType={ace_type}.": "경고: {name} ACE 유형이 ACCESS_ALLOWED_ACE가 아닙니다: AceType={ace_type}.",
        "Warning: {name} ACE has an inheritance flag: AceFlags=0x{ace_flags}.": "경고: {name} ACE에 상속 플래그가 있습니다: AceFlags=0x{ace_flags}.",
        "Warning: {name} ACE is too small to contain the SID: AceSize={ace_size}.": "경고: {name} ACE가 SID를 포함하기에 너무 작습니다: AceSize={ace_size}.",
        "Warning: {name} ConvertSidToStringSidW failed: GetLastError={error}.": "경고: {name} ConvertSidToStringSidW 호출에 실패했습니다: GetLastError={error}.",
        "Warning: {name} ACE SID mismatch: expected={expected}, actual={actual}.": "경고: {name} ACE SID가 일치하지 않습니다: expected={expected}, actual={actual}.",
        "Enter the package name to continue: {pkg} ": "계속하려면 패키지 이름을 입력하세요: {pkg} ",
        "{pkg}: Status file {status}.": "{pkg}: 상태 파일 {status}.",
        "Install location: {path}": "설치 위치: {path}",
        "Optional slug used to derive the package name": "패키지 이름을 만들 때 사용할 선택적 slug",
        "PNG or JPEG launcher icon image": "PNG 또는 JPEG 런처 아이콘 이미지",
        "Icon and theme background color (#RRGGBB)": "아이콘 및 테마 배경색 (#RRGGBB)",
        "Glyph icon foreground color (#RRGGBB)": "글리프 아이콘 전경색 (#RRGGBB)",
        "CSS selector to allow (repeatable)": "허용할 CSS 선택자(반복 입력 가능)",
        "Retain intermediate files under $C2A_HOME/work/<buildId>": "$C2A_HOME/work/<buildId> 아래에 중간 파일 보관",
        "Skip confirmation prompts": "확인 절차 생략",
        "Path to save the circle, square, and squircle icon preview PNG": "원형·정사각형·스퀴클 아이콘 미리보기 PNG 저장 경로",
        "Input exceeds 30 MB ({mb} MB)": "입력 용량이 30MB를 초과했습니다({mb} MB).",
        "{tool} not found.": "필요한 도구가 설치되어 있지 않습니다: {tool}.",
        "Actual": "실제",
        "Google Fonts failure policy": "Google Fonts 실패 정책",
        "Stop the build": "빌드 중단",
        "Warn and use system-font fallback": "경고 후 시스템 폰트로 대체",
        "Strict stops the build if a Google Font fails. Warn-fallback continues without that font and records a warning. This choice applies only when offline bundling is enabled.": "Google Font를 가져오지 못하면 Strict는 빌드를 중단합니다. Warn-fallback은 해당 폰트 없이 계속하고 경고를 기록합니다. 오프라인 번들링을 켠 경우에만 적용됩니다.",
        "Google Fonts licenses vary by family (including OFL, Apache 2.0, and Ubuntu Font Licence). Check the exact family license and preserve required notices before redistribution.": "Google Fonts 라이선스는 패밀리별로 다르며 OFL, Apache 2.0, Ubuntu Font Licence 등이 있습니다. 재배포 전에 해당 폰트의 정확한 라이선스를 확인하고 필수 고지를 포함하세요.",
        "Google Fonts could not be bundled; the system font will be used when available.": "Google Fonts를 오프라인으로 포함하지 못했습니다. 사용 가능한 경우 시스템 폰트가 대신 사용됩니다.",
        "Opaque HTML/body backgrounds can hide desktop window transparency.": "불투명한 HTML/body 배경이 데스크톱 창의 투명 효과를 가릴 수 있습니다.",
        "Font failure policy: strict stops the build; warn-fallback continues with a warning.": "폰트 실패 정책: strict는 빌드를 중단하고 warn-fallback은 경고를 남긴 뒤 계속합니다.",
    }
)

CATALOG_EN = EN
CATALOG_KO = KO
CATALOGS = {"en": EN, "ko": KO}

_LANGUAGE: contextvars.ContextVar[str | None] = contextvars.ContextVar("c2a_language", default=None)


def normalize_language(value: str | None) -> str:
    """Normalize supported language values; every unsupported value falls back to English."""
    if value is None:
        return DEFAULT_LANGUAGE
    normalized = value.strip().lower()
    return normalized if normalized in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def read_persisted_language() -> str:
    """Read the saved language from C2A_HOME, defaulting to English."""
    from .state import read_language_setting

    return read_language_setting()


def write_persisted_language(language: str) -> None:
    """Persist one supported language using the atomic state-file writer."""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError("language must be 'en' or 'ko'")
    from .state import write_language_setting

    write_language_setting(language)


def resolve_language(explicit: str | None = None, environ: dict[str, str] | None = None) -> str:
    """Resolve explicit input, C2A_LANG, the saved language, then English."""
    if explicit is not None:
        return normalize_language(explicit)
    env = os.environ if environ is None else environ
    configured = env.get("C2A_LANG")
    if configured is not None and env.get("C2A_LANG_FROM_HOME") != "1":
        return normalize_language(configured)
    return read_persisted_language()


def get_language() -> str:
    """Return the active context language, falling back to the process environment."""
    return _LANGUAGE.get() or resolve_language()


def set_language(language: str | None) -> contextvars.Token[str | None]:
    """Set the active language in the current context and return its reset token."""
    return _LANGUAGE.set(resolve_language(language))


def reset_language(token: contextvars.Token[str | None]) -> None:
    """Restore the context language saved by set_language()."""
    _LANGUAGE.reset(token)


@contextmanager
def language_context(language: str | None = None) -> Iterator[str]:
    """Bind one language to the current async/task/thread context."""
    token = _LANGUAGE.set(resolve_language(language))
    try:
        yield _LANGUAGE.get() or DEFAULT_LANGUAGE
    finally:
        _LANGUAGE.reset(token)


_INSPECT_TEMPLATES = {
    "Input: {path} ({size} bytes)": "입력: {path} ({size}바이트)",
    "Title : {title}": "제목: {title}",
    "JSX: {found} ({confidence}, blocks={blocks})": "JSX: {found} ({confidence}, 블록={blocks})",
    "React Global: {global}; React script: {script}": "React 전역 객체: {global}; React 스크립트: {script}",
    "External host: {hosts}": "외부 호스트: {hosts}",
    "relative reference {references}": "상대 참조: {references}",
}
EN.update({key: key for key in _INSPECT_TEMPLATES})
KO.update(_INSPECT_TEMPLATES)
EN.update(
    {
        "True": "True",
        "False": "False",
        "none": "none",
        "high": "high",
        "medium": "medium",
        "low": "low",
        "warn": "warn",
        "warning": "warning",
        "error": "error",
        "info": "info",
    }
)
KO.update(
    {
        "True": "예",
        "False": "아니요",
        "none": "없음",
        "high": "높음",
        "medium": "중간",
        "low": "낮음",
        "warn": "경고",
        "warning": "경고",
        "error": "오류",
        "info": "정보",
    }
)
_P2_TRANSLATIONS = {
    "--name": "--name",
    "--profile": "--profile",
    "App name to display in the launcher (otherwise use the locked profile or local HTML metadata)": "앱 이름(미지정 시 잠금 프로필 또는 로컬 HTML 메타데이터 사용)",
    "The selected profile does not exist: ": "선택한 프로필이 없습니다: ",
    "The selected profile and package ID conflict.": "선택한 프로필과 package ID가 일치하지 않습니다.",
    "A locked profile cannot be combined with --fresh-package.": "잠금 프로필과 --fresh-package를 함께 사용할 수 없습니다.",
    "--package cannot be combined with --fresh-package.": "--package와 --fresh-package를 함께 사용할 수 없습니다.",
    "--profile cannot be combined with --fresh-package.": "--profile과 --fresh-package를 함께 사용할 수 없습니다.",
    "The selected profile ID differs from the valid HTML sidecar.": "선택한 프로필 ID와 유효한 HTML sidecar의 ID가 다릅니다.",
    "The selected profile conflicts with the requested package ID.": "선택한 프로필이 요청한 package ID와 충돌합니다.",
    "The HTML sidecar points to a different profile; the explicitly selected registry profile was kept and the sidecar was not overwritten.": "HTML sidecar가 다른 프로필을 가리켜 명시적으로 선택한 레지스트리 프로필을 유지했고 sidecar는 덮어쓰지 않았습니다.",
    "The HTML sidecar conflicts with the local profile registry.": "HTML sidecar가 로컬 프로필 레지스트리와 충돌합니다.",
    "The requested package conflicts with the HTML sidecar or local profile registry.": "요청한 package가 HTML sidecar 또는 로컬 프로필 레지스트리와 충돌합니다.",
    "Select a matching profile or use --fresh-package for a separate app; no profile was overwritten.": "일치하는 프로필을 선택하거나 별도 앱을 만들려면 --fresh-package를 사용하세요. 프로필은 덮어쓰지 않았습니다.",
    "The HTML sidecar differs from the local registry; the registry is authoritative.": "HTML sidecar가 로컬 레지스트리와 다르므로 레지스트리를 우선합니다.",
    "More than one app profile is available or none matches this build.": "사용 가능한 앱 프로필이 여러 개이거나 이 빌드와 일치하는 프로필이 없습니다.",
    "No profile was selected. Candidate profiles: {candidates}": "프로필이 선택되지 않았습니다. 후보 프로필: {candidates}",
    "Specify --profile PROFILE_ID or use --fresh-package.": "--profile PROFILE_ID를 지정하거나 --fresh-package를 사용하세요.",
    "The selected profile is unavailable: {profile_id}": "선택한 프로필을 사용할 수 없습니다: {profile_id}",
    "The profile registry is damaged or unsupported: {path}: {exc}": "프로필 레지스트리가 손상되었거나 지원되지 않습니다: {path}: {exc}",
    "The profile registry uses unsupported future schema version {version}; supported version is 2.": "프로필 레지스트리의 schemaVersion {version}은 지원되지 않는 상위 버전입니다. 지원 버전은 2입니다.",
    "The profile record is invalid: {exc}": "프로필 레코드가 올바르지 않습니다: {exc}",
    "Package ID {package_id} is already locked to another profile.": "package ID {package_id}가 다른 프로필에 이미 잠겨 있습니다.",
    "The profile sidecar is invalid: {target}: {exc}": "프로필 sidecar가 올바르지 않습니다: {target}: {exc}",
    "The profile sidecar uses unsupported future schema version {version}; supported version is 2.": "프로필 sidecar의 schemaVersion {version}은 지원되지 않는 상위 버전입니다. 지원 버전은 2입니다.",
    "The existing profile sidecar conflicts and was not overwritten: {target}": "기존 프로필 sidecar가 충돌하여 덮어쓰지 않았습니다: {target}",
    "The profile sidecar must be a JSON object.": "프로필 sidecar는 JSON 객체여야 합니다.",
    "The sidecar conflicts with the local registry; explicit profile selection is required.": "sidecar가 로컬 레지스트리와 충돌합니다. 프로필을 명시적으로 선택해야 합니다.",
    "The profile sidecar fields or schemaVersion are invalid.": "프로필 sidecar 필드 또는 schemaVersion이 올바르지 않습니다.",
    "The profile registry is damaged or unsupported: ": "프로필 레지스트리가 손상되었거나 지원되지 않습니다: ",
    "The profile record is invalid: ": "프로필 레코드가 올바르지 않습니다: ",
    "The profile sidecar is invalid: ": "프로필 sidecar가 올바르지 않습니다: ",
    "Preserve the profile file and resolve it explicitly; c2a will not reset it.": "프로필 파일을 보존하고 명시적으로 해결하세요. c2a는 초기화하지 않습니다.",
    "profile_id must be a non-empty safe identifier": "profile_id는 비어 있지 않은 안전한 식별자여야 합니다",
    "options must be a JSON object": "options는 JSON 객체여야 합니다",
    "unsupported or sensitive build option: {keys}": "지원하지 않거나 민감한 빌드 옵션입니다: {keys}",
    "invalid value for build option {key}": "빌드 옵션 값이 올바르지 않습니다: {key}",
    "invalid value for build option select_scope": "빌드 옵션 select_scope 값이 올바르지 않습니다",
    "profile must be a JSON object": "profile은 JSON 객체여야 합니다",
    "profile fields do not match schemaVersion 1 or 2": "profile 필드가 schemaVersion 1 또는 2 규격과 일치하지 않습니다",
    "display_name must contain 1 to 40 characters": "display_name은 1~40자여야 합니다",
    "schemaVersion must equal 1 or 2": "schemaVersion은 1 또는 2여야 합니다",
    "profiles must be an array": "profiles는 배열이어야 합니다",
    "duplicate profile_id or package_id": "profile_id 또는 package_id가 중복되었습니다",
    "sidecar fields do not match schemaVersion 1 or 2": "sidecar 필드가 schemaVersion 1 또는 2 규격과 일치하지 않습니다",
    "Auto-filled app name was {length} characters; it was truncated to 40 characters.": "자동 입력된 앱 이름은 {length}자여서 40자로 잘랐습니다.",
    "METADATA_NAME_TRUNCATED": "자동 입력된 앱 이름을 40자로 잘랐습니다.",
    "Locked profile selected · {package}. Name source: {source}. Edit the name only to rename this app.": "잠금 프로필 선택됨 · {package}. 이름 출처: {source}. 이름을 수정하면 이 앱의 표시 이름만 바뀝니다.",
    "Embedded icon was not selected: Unsupported favicon format. The c2a default icon will be used.": "내장 아이콘 형식이 지원되지 않아 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Favicon is not PNG or ICO. The c2a default icon will be used.": "내장 아이콘이 PNG 또는 ICO가 아니어서 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Favicon image cannot be decoded. The c2a default icon will be used.": "내장 아이콘 이미지를 디코딩할 수 없어 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Favicon is too small for automatic selection: {dimensions}. The c2a default icon will be used.": "내장 아이콘 크기({dimensions})가 자동 선택 기준보다 작아 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Only embedded data: URIs are supported. The c2a default icon will be used.": "내장 data: URI만 지원하므로 아이콘을 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Malformed data URI. The c2a default icon will be used.": "data URI 형식이 올바르지 않아 아이콘을 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Data URI decoding failed. The c2a default icon will be used.": "data URI를 디코딩하지 못해 아이콘을 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "Embedded icon was not selected: Data URI exceeds the metadata size limit. The c2a default icon will be used.": "data URI가 메타데이터 크기 제한을 초과해 아이콘을 선택하지 않았습니다. c2a 기본 아이콘을 사용합니다.",
    "The profile registry is missing while package state exists.": "package 상태가 남아 있지만 프로필 레지스트리가 없습니다.",
    "Use --package for an exact package recovery, or restore a valid HTML sidecar.": "정확한 package 복구에는 --package를 사용하거나 유효한 HTML sidecar를 복원하세요.",
    "Package ID derived from name — profile locked": "패키지 ID가 이름에서 파생됨 — 프로필 고정됨",
    "explicit option": "명시 옵션",
    "selected profile": "선택한 프로필",
    "data URI manifest.name": "data URI manifest.name",
    "HTML title": "HTML title",
    "c2a default": "c2a 기본값",
    "data URI manifest icon": "data URI manifest 아이콘",
    "data URI favicon": "data URI favicon",
    "HTML meta theme-color": "HTML meta theme-color",
    "data URI manifest.theme_color": "data URI manifest.theme_color",
    "data URI manifest.orientation": "data URI manifest.orientation",
    "HTML data-orientation": "HTML data-orientation",
    "The embedded icon is {width}x{height}px; icons from 32px to 95px are used with a quality warning.": "내장 아이콘 크기는 {width}x{height}px입니다. 32~95px 아이콘은 사용하되 품질 경고를 표시합니다.",
    "Embedded icon was not selected: {exc}. The c2a default icon will be used.": "내장 아이콘을 선택하지 않았습니다: {exc}. c2a 기본 아이콘을 사용합니다.",
    "The APK is ready, but the profile sidecar could not be saved: ": "APK는 준비됐지만 프로필 sidecar를 저장하지 못했습니다: ",
    "Profile sidecar not ready": "프로필 sidecar가 아직 준비되지 않았습니다.",
    "The profile sidecar JSON is invalid.": "프로필 sidecar JSON이 올바르지 않습니다.",
    "The recovery request is invalid.": "복구 요청이 올바르지 않습니다.",
    "Explicitly confirm one exact recovery candidate.": "정확한 복구 후보 하나를 명시적으로 확인하세요.",
    "No exact state/certificate recovery candidate matches this package.": "이 package와 상태/인증서 지문이 정확히 일치하는 복구 후보가 없습니다.",
    "The profile registry already contains records.": "프로필 레지스트리에 이미 기록이 있습니다.",
}
_P3_TRANSLATIONS = {
    "The c2a UI, API, and preview server must use a loopback host.": "c2a UI, API, 미리보기 서버는 loopback 주소에서 실행해야 합니다.",
    "Use --host 127.0.0.1. LAN sharing uses a separate temporary download listener.": "--host 127.0.0.1을 사용하세요. LAN 공유는 별도의 임시 다운로드 리스너를 사용합니다.",
    "The APK is not ready to share.": "공유할 APK가 아직 준비되지 않았습니다.",
    "A phone-download share session is already active.": "휴대폰 다운로드 공유 세션이 이미 실행 중입니다.",
    "No supported LAN address is available.": "사용할 수 있는 LAN 주소가 없습니다.",
    "Could not start the temporary download share.": "임시 다운로드 공유를 시작하지 못했습니다.",
    "The share request is invalid.": "공유 요청이 올바르지 않습니다.",
    "The share session is no longer active.": "공유 세션이 더 이상 활성 상태가 아닙니다.",
    "The selected network address is not available in this share session.": "선택한 네트워크 주소를 이 공유 세션에서 사용할 수 없습니다.",
}
_P4_TRANSLATIONS = {
    "Keep the screen on while this app runs (may increase battery use).": "앱 실행 중 화면을 계속 켜 둡니다(배터리 소모가 늘 수 있음).",
    "Allow media autoplay without a user gesture (media may play sound).": "사용자 제스처 없이 미디어 자동 재생을 허용합니다(소리가 재생될 수 있음).",
    "Autoplay media was detected; enable media autoplay support if the app requires it.": "미디어 자동 재생 요소가 감지되었습니다. 앱에 필요한 경우 미디어 자동 재생을 허용하세요.",
    "Keep screen on": "화면 켜짐 유지",
    "Keeping the screen on may use more battery.": "화면을 계속 켜 두면 배터리 소모가 늘 수 있습니다.",
    "Allow media autoplay": "미디어 자동 재생 허용",
    "Media may play automatically, including sound.": "소리를 포함한 미디어가 자동 재생될 수 있습니다.",
    "Autoplay was detected. You can enable media autoplay for this app.": "자동 재생 시도가 감지되었습니다. 이 앱에서 미디어 자동 재생을 허용할 수 있습니다.",
    "Enable media autoplay": "미디어 자동 재생 허용",
}
EN.update({key: key for key in _P2_TRANSLATIONS})
KO.update(_P2_TRANSLATIONS)
EN.update({key: key for key in _P3_TRANSLATIONS})
KO.update(_P3_TRANSLATIONS)
EN.update({key: key for key in _P4_TRANSLATIONS})
KO.update(_P4_TRANSLATIONS)
_P5_TRANSLATIONS = {
    "ADB is not available.": "ADB를 사용할 수 없습니다.",
    "Android Debug Bridge (ADB) is not available.": "Android Debug Bridge(ADB)를 사용할 수 없습니다.",
    "Managed Platform-Tools are unavailable for {selected}.": "{selected} 운영체제에서는 관리형 Platform-Tools를 사용할 수 없습니다.",
    "The Platform-Tools URL is not on the official host.": "Platform-Tools URL이 공식 호스트가 아닙니다.",
    "ADB command could not be completed: {exc}.": "ADB 명령을 완료하지 못했습니다: {exc}.",
    "ADB device discovery failed due to a permission or server error.": "권한 또는 서버 오류로 ADB 기기를 탐지하지 못했습니다.",
    "The ADB serial is invalid or wireless ADB is not supported.": "ADB serial이 올바르지 않거나 무선 ADB가 지원되지 않습니다.",
    "The selected ADB serial is not attached.": "선택한 ADB serial이 연결되어 있지 않습니다.",
    "The Android device is unauthorized.": "Android 기기가 USB 디버깅 승인을 받지 않았습니다.",
    "The Android device is offline.": "Android 기기가 오프라인입니다.",
    "The Android device is not ready: {status}.": "Android 기기를 사용할 수 없습니다: {status}.",
    "The installed package versionCode could not be read with confidence.": "설치된 패키지 versionCode를 확실히 읽지 못했습니다.",
    "The installed package versionCode is outside the supported range: {value}.": "설치된 패키지 versionCode가 지원 범위를 벗어났습니다: {value}.",
    "Device installation cannot be combined with --dry-run.": "기기 설치와 --dry-run을 함께 사용할 수 없습니다.",
    "ADB downgrade mode requires an explicit versionCode.": "ADB 다운그레이드 모드에는 명시적 versionCode가 필요합니다.",
    "The next versionCode would exceed Android's limit: {chosen}.": "다음 versionCode가 Android 상한을 초과합니다: {chosen}.",
    "The requested versionCode is invalid.": "요청한 versionCode가 올바르지 않습니다.",
    "The requested versionCode exceeds Android's limit: {chosen}.": "요청한 versionCode가 Android 상한을 초과합니다: {chosen}.",
    "The same package is already installed with a different signing key; it cannot be updated.": "같은 패키지의 기존 설치본과 서명 키가 달라 업데이트할 수 없습니다.",
    "Keep existing data by building with the original signing key. Removing the existing app may delete its data.": "기존 데이터를 유지하려면 원래 서명 키로 빌드한 APK가 필요합니다. 기존 앱을 제거하면 앱 데이터가 삭제될 수 있습니다.",
    "The APK versionCode is not newer than the installed version.": "APK versionCode가 기기에 설치된 버전보다 높지 않습니다.",
    "The device does not have enough storage to install the APK.": "기기에 APK를 설치할 저장 공간이 부족합니다.",
    "The device blocked installation by user or policy settings.": "사용자 설정 또는 정책으로 기기 설치가 차단되었습니다.",
    "Android rejected the APK as invalid.": "Android가 APK를 올바르지 않은 파일로 거부했습니다.",
    "ADB could not install the APK.": "ADB가 APK를 설치하지 못했습니다.",
    "The APK path does not identify a file.": "APK 경로가 파일을 가리키지 않습니다.",
    "ADB could not launch the app.": "ADB가 앱을 실행하지 못했습니다.",
    "The device build plan has expired.": "기기 빌드 계획이 만료되었습니다.",
    "The selected device changed after confirmation.": "확인 후 선택한 기기가 변경되었습니다.",
    "The installed version changed after confirmation.": "확인 후 설치된 versionCode가 변경되었습니다.",
    "The installed version changed during the build.": "빌드 중 설치된 versionCode가 변경되었습니다.",
    "The built APK does not match the confirmed device plan.": "빌드된 APK가 확인한 기기 계획과 일치하지 않습니다.",
    "The version downgrade was not explicitly confirmed.": "버전 다운그레이드를 명시적으로 확인하지 않았습니다.",
    "ADB downgrade mode is not valid for this build plan.": "이 빌드 계획에는 ADB 다운그레이드 모드를 사용할 수 없습니다.",
    "Explicit license and source consent is required before downloading managed Platform-Tools.": "관리형 Platform-Tools를 다운로드하기 전에 라이선스와 출처에 명시적으로 동의해야 합니다.",
    "Official Android Platform-Tools are installed.": "공식 Android Platform-Tools 설치가 완료되었습니다.",
    "version_code must be an integer from 1 to 2100000000.": "version_code는 1~2100000000 사이의 정수여야 합니다.",
    "The device build request is invalid.": "기기 빌드 요청이 올바르지 않습니다.",
    "An HTML string and a selected device serial are required.": "HTML 문자열과 선택한 기기 serial이 필요합니다.",
    "The APK build tools are not ready.": "APK 빌드 도구가 준비되지 않았습니다.",
    "The HTML exceeds 30MB.": "HTML이 30MB를 초과합니다.",
    "A selected device serial is required.": "선택한 기기 serial이 필요합니다.",
    "Device install options must be booleans.": "기기 설치 옵션은 참/거짓 값이어야 합니다.",
    "versionCode must be an integer.": "versionCode는 정수여야 합니다.",
    "Could not prepare the device build plan: {exc}.": "기기 빌드 계획을 준비하지 못했습니다: {exc}.",
    "The device build plan is invalid.": "기기 빌드 계획이 올바르지 않습니다.",
    "The device build/install action was not confirmed.": "기기 빌드 및 설치 작업을 확인하지 않았습니다.",
    "VERSION_DOWNGRADE": "VERSION_DOWNGRADE",
    "ADB device discovery failed. Use `adb devices -l` to diagnose.": "ADB 기기 탐지에 실패했습니다. `adb devices -l`로 진단하세요.",
    "ADB path": "ADB 경로",
    "ADB": "ADB",
    "system": "시스템 설치",
    "managed": "관리형 설치",
    "model unknown": "모델 알 수 없음",
    "device": "연결됨",
    "unauthorized": "승인 필요",
    "offline": "오프라인",
    "Installation complete": "설치 완료",
    "Installation failed": "설치 실패",
    "Could not load ADB status.": "ADB 상태를 불러오지 못했습니다.",
    "Could not start installation.": "설치를 시작하지 못했습니다.",
    "Could not start the installation.": "설치를 시작하지 못했습니다.",
    "Download official ADB tools": "공식 ADB 도구 다운로드",
    "Android device install (ADB)": "Android 기기 설치(ADB)",
    "System-installed ADB is preferred. Device discovery uses USB only; wireless ADB and log collection are not supported.": "시스템 설치 ADB를 우선 사용합니다. 기기 탐지는 USB만 지원하며 무선 ADB와 로그 수집은 지원하지 않습니다.",
    "Choose one connected USB device": "연결된 USB 기기 하나를 선택하세요",
    "No device selected": "기기 선택 안 됨",
    "If more than one device is attached, select the exact serial and model. Unauthorized or offline devices cannot be used.": "기기가 여러 대면 정확한 serial과 모델을 선택하세요. 승인되지 않았거나 오프라인인 기기는 사용할 수 없습니다.",
    "Advanced install options": "고급 설치 옵션",
    "Explicit versionCode (optional)": "명시적 versionCode(선택)",
    "Automatic from local and device state": "로컬 및 기기 상태로 자동 계산",
    "An explicit value at or below the installed version is not changed; it raises VERSION_DOWNGRADE before the build.": "설치된 버전 이하의 명시 값은 변경하지 않으며, 빌드 전에 VERSION_DOWNGRADE 경고를 표시합니다.",
    "Allow Android version downgrade (-d)": "Android 버전 다운그레이드 허용(-d)",
    "Only used after a separate confirmation naming this device, package, and versionCode.": "이 기기·패키지·versionCode를 명시한 별도 확인을 거친 경우에만 사용합니다.",
    "Launch the app after install": "설치 후 앱 실행",
    "Build & install": "빌드 및 설치",
    "ADB is not available. Use the system SDK or explicitly opt in to the official managed download.": "ADB를 찾을 수 없습니다. 시스템 SDK를 사용하거나 공식 관리형 다운로드를 별도로 선택하세요.",
    "Choose a connected USB device first.": "먼저 연결된 USB 기기를 선택하세요.",
    "The explicit versionCode must be an integer from 1 to 2100000000.": "명시적 versionCode는 1~2100000000 사이의 정수여야 합니다.",
    "VERSION_DOWNGRADE: versionCode {requested} is not greater than device versionCode {installed}. Enable the advanced downgrade option and confirm to use -d, or choose a higher value.": "VERSION_DOWNGRADE: versionCode {requested}가 기기 versionCode {installed} 이하입니다. 고급 다운그레이드 옵션을 켜고 확인해 -d를 사용하거나 더 큰 값을 선택하세요.",
    "Build package {package} on {serial} ({model}) with versionCode {code}?": "{serial}({model})에서 패키지 {package}를 versionCode {code}로 빌드하고 설치할까요?",
    "The installed versionCode is {installed}; this action uses ADB -d and may roll back the app. Continue?": "설치된 versionCode는 {installed}입니다. 이 작업은 ADB -d를 사용해 앱 버전을 되돌릴 수 있습니다. 계속할까요?",
    "Device plan failed": "기기 계획을 만들지 못했습니다",
    "Installed device": "설치 기기",
    "Device versionCode calculation": "기기 versionCode 계산",
    "Installed and launched on {serial}.": "{serial}에 설치하고 실행했습니다.",
    "Installed on {serial}.": "{serial}에 설치했습니다.",
}
EN.update({key: key for key in _P5_TRANSLATIONS})
KO.update(_P5_TRANSLATIONS)
_P5_ADB_ERROR_TRANSLATIONS = {
    "The selected ADB serial is not attached as a USB device.": "선택한 ADB serial이 USB 기기로 연결되어 있지 않습니다.",
    "Use a system-installed Android SDK Platform-Tools on this operating system.": "이 운영체제에서 시스템에 설치된 Android SDK Platform-Tools를 사용하세요.",
    "The Platform-Tools URL is not on the official host.": "Platform-Tools URL이 공식 호스트를 가리키지 않습니다.",
    "Use the system ADB or explicitly install the official managed Platform-Tools 37.0.3.": "시스템 ADB를 사용하거나 공식 관리형 Platform-Tools 37.0.3을 명시적으로 설치하세요.",
    "Check ADB installation and USB debugging, then run `adb devices -l` manually.": "ADB 설치와 USB 디버깅을 확인한 후 `adb devices -l`을 직접 실행하세요.",
    "Check USB debugging and run `adb devices -l` manually.": "USB 디버깅을 확인하고 `adb devices -l`을 직접 실행하세요.",
    "Check USB debugging and run `adb devices -l` manually; no device logs were collected.": "USB 디버깅을 확인하고 `adb devices -l`을 직접 실행하세요. 기기 로그는 수집되지 않았습니다.",
    "Select one USB device serial shown by `adb devices -l`.": "`adb devices -l`에 표시된 USB 기기 serial 하나를 선택하세요.",
    "Refresh the device list and select a connected USB device.": "기기 목록을 새로 고친 후 연결된 USB 기기를 선택하세요.",
    "Unlock the phone and approve the USB debugging RSA prompt, then refresh devices.": "휴대폰 잠금을 해제하고 USB 디버깅 RSA 승인 창을 승인한 후 기기 목록을 새로 고치세요.",
    "Reconnect USB, then run `adb devices -l` manually.": "USB를 다시 연결한 후 `adb devices -l`을 직접 실행하세요.",
    "Check the package on the selected device and run `adb -s SERIAL shell dumpsys package PACKAGE` manually.": "선택한 기기의 패키지를 확인하고 `adb -s SERIAL shell dumpsys package PACKAGE`를 직접 실행하세요.",
    "Verify the package with `adb shell dumpsys package PACKAGE` before building or installing.": "빌드하거나 설치하기 전에 `adb shell dumpsys package PACKAGE`로 패키지를 확인하세요.",
    "Use a normal build command to install on a device.": "기기에 설치하려면 일반 빌드 명령을 사용하세요.",
    "Specify --version-code and confirm the downgrade interactively.": "--version-code를 지정하고 대화형 확인에서 다운그레이드를 승인하세요.",
    "Choose a new package or review the local and installed versionCode values.": "새 패키지를 선택하거나 로컬 및 설치된 versionCode 값을 검토하세요.",
    "Specify a positive integer for --version-code.": "--version-code에 양의 정수를 지정하세요.",
    "Choose a value from 1 to 2100000000.": "1부터 2100000000 사이의 값을 선택하세요.",
    "Use a higher versionCode, or explicitly confirm --allow-downgrade for this install.": "더 높은 versionCode를 사용하거나 이 설치에 --allow-downgrade를 명시적으로 승인하세요.",
    "Free device storage and retry the install.": "기기 저장 공간을 확보한 후 설치를 다시 시도하세요.",
    "Unlock the phone and review its installation/security prompts.": "휴대폰 잠금을 해제하고 설치 및 보안 안내를 확인하세요.",
    "Verify the APK file and its package metadata.": "APK 파일과 패키지 메타데이터를 확인하세요.",
    "Check USB debugging and run `adb -s SERIAL install -r APK` manually; no app data was removed.": "USB 디버깅을 확인하고 `adb -s SERIAL install -r APK`를 직접 실행하세요. 앱 데이터는 삭제되지 않았습니다.",
    "Select the absolute path of a verified APK.": "검증된 APK의 절대 경로를 선택하세요.",
    "Confirm that the APK installed successfully and that the package has a launcher activity.": "APK가 성공적으로 설치되었고 패키지에 런처 activity가 있는지 확인하세요.",
    "Refresh the device and confirm the build/install plan again.": "기기를 새로 고치고 빌드 및 설치 계획을 다시 확인하세요.",
    "Refresh the device list and confirm the plan again.": "기기 목록을 새로 고치고 계획을 다시 확인하세요.",
    "Refresh the device and confirm the updated versionCode plan.": "기기를 새로 고치고 업데이트된 versionCode 계획을 확인하세요.",
    "Confirm the explicit downgrade option before starting this build/install.": "이 빌드 및 설치를 시작하기 전에 명시적 다운그레이드 옵션을 승인하세요.",
    "Confirm the exact device, package, and versionCode before starting the install.": "설치를 시작하기 전에 정확한 기기, 패키지 및 versionCode를 확인하세요.",
    "Use downgrade mode only with an explicitly entered lower or equal versionCode.": "명시적으로 입력한 더 낮거나 같은 versionCode를 사용할 때만 다운그레이드 모드를 사용하세요.",
    "Review the report and create a fresh plan before installing.": "보고서를 검토하고 설치하기 전에 새 계획을 만드세요.",
    "Refresh the device and confirm the updated versionCode plan before installing.": "기기를 새로 고치고 설치하기 전에 업데이트된 versionCode 계획을 확인하세요.",
}
EN.update({key: key for key in _P5_ADB_ERROR_TRANSLATIONS})
KO.update(_P5_ADB_ERROR_TRANSLATIONS)
EN.update({
    "Project folder": "Project folder",
    "Project ZIP": "Project ZIP",
    "Choose a folder containing HTML and its referenced assets.": "Choose a folder containing HTML and its referenced assets.",
    "Upload a ZIP containing HTML and its referenced assets.": "Upload a ZIP containing HTML and its referenced assets.",
    "HTML entry file": "HTML entry file",
    "Choose an HTML entry file": "Choose an HTML entry file",
    "Choose the HTML file to build. References may not load in the plain-text preview.": "Choose the HTML file to build. References may not load in the plain-text preview.",
    "Choose an HTML entry file before building.": "Choose an HTML entry file before building.",
    "{count} files selected": "{count} files selected",
})
KO.update({
    "Project folder": "프로젝트 폴더",
    "Project ZIP": "프로젝트 ZIP",
    "Choose a folder containing HTML and its referenced assets.": "HTML과 참조된 리소스가 들어 있는 폴더를 선택하세요.",
    "Upload a ZIP containing HTML and its referenced assets.": "HTML과 참조된 리소스가 들어 있는 ZIP을 업로드하세요.",
    "HTML entry file": "HTML 시작 파일",
    "Choose an HTML entry file": "HTML 시작 파일을 선택하세요",
    "Choose the HTML file to build. References may not load in the plain-text preview.": "빌드할 HTML 파일을 선택하세요. 일반 텍스트 미리보기에서는 참조 리소스가 표시되지 않을 수 있습니다.",
    "Choose an HTML entry file before building.": "빌드하기 전에 HTML 시작 파일을 선택하세요",
    "{count} files selected": "{count}개 파일 선택됨",
})
EN["Enable the optional on-screen keyboard controls."] = "Enable the optional on-screen keyboard controls."
KO["Enable the optional on-screen keyboard controls."] = "선택적 화면 키보드 조작을 활성화합니다."
EN.update({
    "Export a Windows/Linux desktop app": "Export a Windows/Linux desktop app",
    "HTML file, project folder, or ZIP archive to export": "HTML file, project folder, or ZIP archive to export",
    "Project-relative entry HTML path when the project has multiple HTML files": "Project-relative entry HTML path when the project has multiple HTML files",
    "Stable app storage ID (1–64 lowercase ASCII letters, digits, . _ -)": "Stable app storage ID (1–64 lowercase ASCII letters, digits, . _ -)",
    "App name shown in the desktop window": "App name shown in the desktop window",
    "PNG or JPEG window icon image": "PNG or JPEG window icon image",
    "app/icon.png changes the running window icon only; the Windows executable's embedded file icon is unchanged.": "app/icon.png changes the running window icon only; the Windows executable's embedded file icon is unchanged.",
    "Output folder or archive path": "Output folder or archive path",
    "Desktop app exported: ": "Desktop app exported: ",
    "Platform: ": "Platform: ",
    "Template executable SHA-256: ": "Template executable SHA-256: ",
    "An entry HTML file must be selected.": "An entry HTML file must be selected.",
    "Specify --entry with a project-relative HTML path.": "Specify --entry with a project-relative HTML path.",
    "A desktop path is invalid.": "A desktop path is invalid.",
    "Use relative POSIX paths without backslashes.": "Use relative POSIX paths without backslashes.",
    "A desktop path is unsafe.": "A desktop path is unsafe.",
    "Do not use absolute paths or parent-directory segments.": "Do not use absolute paths or parent-directory segments.",
    "A desktop path is empty.": "A desktop path is empty.",
    "The desktop {label} is invalid.": "The desktop {label} is invalid.",
    "Use 1–64 lowercase ASCII letters, digits, dots, underscores, or hyphens; avoid '..' and reserved Windows names.": "Use 1–64 lowercase ASCII letters, digits, dots, underscores, or hyphens; avoid '..' and reserved Windows names.",
    "The desktop template manifest must list hashed files.": "The desktop template manifest must list hashed files.",
    "Add a files array with path and sha256 entries.": "Add a files array with path and sha256 entries.",
    "A desktop template file entry is invalid.": "A desktop template file entry is invalid.",
    "A desktop template file entry is missing path or sha256.": "A desktop template file entry is missing path or sha256.",
    "The desktop template manifest contains a duplicate path or invalid SHA-256.": "The desktop template manifest contains a duplicate path or invalid SHA-256.",
    "The desktop template manifest lists more than one executable.": "The desktop template manifest lists more than one executable.",
    "The desktop template manifest is missing its executable path.": "The desktop template manifest is missing its executable path.",
    "The desktop executable is not listed in the template manifest.": "The desktop executable is not listed in the template manifest.",
    "The desktop executable SHA-256 conflicts with the files list.": "The desktop executable SHA-256 conflicts with the files list.",
    "The desktop platform is unsupported.": "The desktop platform is unsupported.",
    "Choose windows or linux.": "Choose windows or linux.",
    "The desktop template path contains a symbolic link.": "The desktop template path contains a symbolic link.",
    "Could not read the desktop template manifest: {exc}": "Could not read the desktop template manifest: {exc}",
    "The desktop template manifest must be an object.": "The desktop template manifest must be an object.",
    "The desktop template platform or architecture is unsupported.": "The desktop template platform or architecture is unsupported.",
    "Use the matching x86_64 template.": "Use the matching x86_64 template.",
    "The desktop template contains a symbolic link.": "The desktop template contains a symbolic link.",
    "The desktop template files do not match the manifest.": "The desktop template files do not match the manifest.",
    "Restore the complete template package.": "Restore the complete template package.",
    "A desktop template file is missing.": "A desktop template file is missing.",
    "Install a complete desktop template.": "Install a complete desktop template.",
    "The desktop template hash does not match: {relative}": "The desktop template hash does not match: {relative}",
    "Restore the unmodified template files.": "Restore the unmodified template files.",
    "The supplied icon could not be decoded: {exc}": "The supplied icon could not be decoded: {exc}",
    "The desktop patch options contain an unsupported key.": "The desktop patch options contain an unsupported key.",
    "The desktop project file is not bytes: {rel}": "The desktop project file is not bytes: {rel}",
    "The desktop THIRD_PARTY_NOTICES file is missing.": "The desktop THIRD_PARTY_NOTICES file is missing.",
    "Restore the packaged common desktop resources.": "Restore the packaged common desktop resources.",
    "The desktop platform and format combination is unsupported.": "The desktop platform and format combination is unsupported.",
    "The desktop name is invalid.": "The desktop name is invalid.",
    "The desktop entry file is missing.": "The desktop entry file is missing.",
    "Select an existing project entry path.": "Select an existing project entry path.",
    "The desktop output already exists.": "The desktop output already exists.",
    "Choose a new output path.": "Choose a new output path.",
    "An HTML file or project folder is required.": "An HTML file or project folder is required.",
    "A desktop entry HTML file must be selected.": "A desktop entry HTML file must be selected.",
    "A desktop application name is required.": "A desktop application name is required.",
    "A desktop identifier is required.": "A desktop identifier is required.",
    "Unsupported desktop platform.": "Unsupported desktop platform.",
    "Unsupported desktop output format.": "Unsupported desktop output format.",
    "The desktop job server is shutting down.": "The desktop job server is shutting down.",
    "The desktop job queue is full.": "The desktop job queue is full.",
    "Desktop export templates are unavailable.": "Desktop export templates are unavailable.",
    "Desktop exporter produced no output.": "Desktop exporter produced no output.",
    "Desktop output is not ready.": "Desktop output is not ready.",
})
KO.update({
    "Export a Windows/Linux desktop app": "Windows/Linux 데스크톱 앱 내보내기",
    "HTML file, project folder, or ZIP archive to export": "내보낼 HTML 파일, 프로젝트 폴더 또는 ZIP 압축 파일",
    "Project-relative entry HTML path when the project has multiple HTML files": "프로젝트에 HTML 파일이 여러 개일 때 프로젝트 기준 시작 HTML 경로",
    "Stable app storage ID (1–64 lowercase ASCII letters, digits, . _ -)": "안정적인 앱 저장소 ID(소문자 ASCII 영문자·숫자·. _ - 1~64자)",
    "App name shown in the desktop window": "데스크톱 창에 표시할 앱 이름",
    "PNG or JPEG window icon image": "PNG 또는 JPEG 창 아이콘 이미지",
    "app/icon.png changes the running window icon only; the Windows executable's embedded file icon is unchanged.": "app/icon.png는 실행 중 창 아이콘만 바꾸며 Windows 실행 파일에 포함된 파일 아이콘은 바뀌지 않습니다.",
    "Output folder or archive path": "출력 폴더 또는 압축 파일 경로",
    "Desktop app exported: ": "데스크톱 앱 내보내기 완료: ",
    "Platform: ": "플랫폼: ",
    "Template executable SHA-256: ": "템플릿 실행 파일 SHA-256: ",
    "An entry HTML file must be selected.": "시작 HTML 파일을 선택해야 합니다.",
    "Specify --entry with a project-relative HTML path.": "--entry에 프로젝트 기준 HTML 경로를 지정하세요.",
    "A desktop path is invalid.": "데스크톱 경로가 올바르지 않습니다.",
    "Use relative POSIX paths without backslashes.": "백슬래시가 없는 상대 POSIX 경로를 사용하세요.",
    "A desktop path is unsafe.": "데스크톱 경로가 안전하지 않습니다.",
    "Do not use absolute paths or parent-directory segments.": "절대 경로나 상위 디렉터리 구간은 사용할 수 없습니다.",
    "A desktop path is empty.": "데스크톱 경로가 비어 있습니다.",
    "The desktop {label} is invalid.": "데스크톱 {label}이(가) 올바르지 않습니다.",
    "Use 1–64 lowercase ASCII letters, digits, dots, underscores, or hyphens; avoid '..' and reserved Windows names.": "소문자 ASCII 영문자·숫자·점·밑줄·하이픈 1~64자를 사용하고 '..'와 Windows 예약 이름은 피하세요.",
    "The desktop template manifest must list hashed files.": "데스크톱 템플릿 manifest에 해시가 포함된 파일 목록이 필요합니다.",
    "Add a files array with path and sha256 entries.": "path와 sha256 항목이 있는 files 배열을 추가하세요.",
    "A desktop template file entry is invalid.": "데스크톱 템플릿 파일 항목이 올바르지 않습니다.",
    "A desktop template file entry is missing path or sha256.": "데스크톱 템플릿 파일 항목에 path 또는 sha256가 없습니다.",
    "The desktop template manifest contains a duplicate path or invalid SHA-256.": "데스크톱 템플릿 manifest에 중복 경로 또는 잘못된 SHA-256이 있습니다.",
    "The desktop template manifest lists more than one executable.": "데스크톱 템플릿 manifest에 실행 파일이 여러 개 지정되어 있습니다.",
    "The desktop template manifest is missing its executable path.": "데스크톱 템플릿 manifest에 실행 파일 경로가 없습니다.",
    "The desktop executable is not listed in the template manifest.": "데스크톱 실행 파일이 템플릿 manifest에 포함되지 않았습니다.",
    "The desktop executable SHA-256 conflicts with the files list.": "데스크톱 실행 파일 SHA-256이 파일 목록과 일치하지 않습니다.",
    "The desktop platform is unsupported.": "데스크톱 플랫폼을 지원하지 않습니다.",
    "Choose windows or linux.": "windows 또는 linux를 선택하세요.",
    "The desktop template path contains a symbolic link.": "데스크톱 템플릿 경로에 심볼릭 링크가 있습니다.",
    "Could not read the desktop template manifest: {exc}": "데스크톱 템플릿 manifest를 읽지 못했습니다: {exc}",
    "The desktop template manifest must be an object.": "데스크톱 템플릿 manifest는 객체여야 합니다.",
    "The desktop template platform or architecture is unsupported.": "데스크톱 템플릿 플랫폼 또는 아키텍처를 지원하지 않습니다.",
    "Use the matching x86_64 template.": "일치하는 x86_64 템플릿을 사용하세요.",
    "The desktop template contains a symbolic link.": "데스크톱 템플릿에 심볼릭 링크가 있습니다.",
    "The desktop template files do not match the manifest.": "데스크톱 템플릿 파일이 manifest와 일치하지 않습니다.",
    "Restore the complete template package.": "완전한 템플릿 패키지를 복원하세요.",
    "A desktop template file is missing.": "데스크톱 템플릿 파일이 없습니다.",
    "Install a complete desktop template.": "완전한 데스크톱 템플릿을 설치하세요.",
    "The desktop template hash does not match: {relative}": "데스크톱 템플릿 해시가 일치하지 않습니다: {relative}",
    "Restore the unmodified template files.": "수정되지 않은 템플릿 파일을 복원하세요.",
    "The supplied icon could not be decoded: {exc}": "제공된 아이콘을 디코딩하지 못했습니다: {exc}",
    "The desktop patch options contain an unsupported key.": "데스크톱 패치 옵션에 지원되지 않는 키가 있습니다.",
    "The desktop project file is not bytes: {rel}": "데스크톱 프로젝트 파일이 바이트 형식이 아닙니다: {rel}",
    "The desktop THIRD_PARTY_NOTICES file is missing.": "데스크톱 THIRD_PARTY_NOTICES 파일이 없습니다.",
    "Restore the packaged common desktop resources.": "패키지 공통 데스크톱 리소스를 복원하세요.",
    "The desktop platform and format combination is unsupported.": "데스크톱 플랫폼과 출력 형식 조합을 지원하지 않습니다.",
    "The desktop name is invalid.": "데스크톱 앱 이름이 올바르지 않습니다.",
    "The desktop entry file is missing.": "데스크톱 시작 파일이 없습니다.",
    "Select an existing project entry path.": "프로젝트에 존재하는 시작 경로를 선택하세요.",
    "The desktop output already exists.": "데스크톱 출력 경로가 이미 존재합니다.",
    "Choose a new output path.": "새 출력 경로를 선택하세요.",
    "An HTML file or project folder is required.": "HTML 파일 또는 프로젝트 폴더가 필요합니다.",
    "A desktop entry HTML file must be selected.": "데스크톱 시작 HTML 파일을 선택해야 합니다.",
    "A desktop application name is required.": "데스크톱 앱 이름이 필요합니다.",
    "A desktop identifier is required.": "데스크톱 식별자가 필요합니다.",
    "Unsupported desktop platform.": "지원하지 않는 데스크톱 플랫폼입니다.",
    "Unsupported desktop output format.": "지원하지 않는 데스크톱 출력 형식입니다.",
    "The desktop job server is shutting down.": "데스크톱 작업 서버를 종료하고 있습니다.",
    "The desktop job queue is full.": "데스크톱 작업 대기열이 가득 찼습니다.",
    "Desktop export templates are unavailable.": "데스크톱 내보내기 템플릿을 사용할 수 없습니다.",
    "Desktop exporter produced no output.": "데스크톱 내보내기 결과물이 생성되지 않았습니다.",
    "Desktop output is not ready.": "데스크톱 출력이 준비되지 않았습니다.",
})
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?:![rsa])?(?::[^{}]*)?\}")
_TEMPLATE_CACHE: dict[str, re.Pattern[str]] = {}


def _template_pattern(template: str) -> re.Pattern[str]:
    cached = _TEMPLATE_CACHE.get(template)
    if cached is not None:
        return cached
    chunks: list[str] = []
    cursor = 0
    seen: set[str] = set()
    for match in _PLACEHOLDER.finditer(template):
        chunks.append(re.escape(template[cursor:match.start()]))
        name = match.group(1)
        if name in seen:
            chunks.append(f"(?P={name})")
        else:
            chunks.append(f"(?P<{name}>.+?)")
            seen.add(name)
        cursor = match.end()
    chunks.append(re.escape(template[cursor:]))
    pattern = re.compile("^" + "".join(chunks) + "$")
    _TEMPLATE_CACHE[template] = pattern
    return pattern


def _template_specificity(template: str) -> tuple[int, int, int]:
    placeholders = tuple(_PLACEHOLDER.finditer(template))
    literal_length = len(_PLACEHOLDER.sub("", template))
    return literal_length, -len(placeholders), len(template)


def _format_captured_template(template: str, values: dict[str, str]) -> str:
    """Render translated text using already-formatted source values as plain strings."""
    parts: list[str] = []
    try:
        for literal, field_name, _format_spec, _conversion in Formatter().parse(template):
            parts.append(literal)
            if field_name is not None:
                if field_name not in values:
                    return template
                # Source messages already applied conversions and format specs. Reapplying
                # them to regex-captured strings can fail, e.g. "00000001" with :08x.
                parts.append(values[field_name])
    except ValueError:
        return template
    return "".join(parts)


def translate(message: str, language: str | None = None) -> str:
    """Translate exact messages, complete templates, and catalogued dynamic prefixes."""
    lang = get_language() if language is None else normalize_language(language)
    if lang == "en" or not message:
        return message
    direct = KO.get(message)
    if direct is not None:
        return direct
    # Match formatted messages such as "Input exceeds 30 MB (12 bytes)" against
    # their catalog template while preserving the runtime values.
    for _template, translated, pattern in _TEMPLATE_TRANSLATIONS:
        match = pattern.fullmatch(message)
        if match:
            return _format_captured_template(translated, match.groupdict())
    # Some dynamic messages are assembled as ``prefix + value`` rather than
    # formatted from a ``{value}`` template. Match only anchored catalog
    # prefixes and prefer the most specific one, preserving the runtime value.
    for source, translated in _PREFIX_TRANSLATIONS:
        if message.startswith(source):
            return translated + message[len(source) :]
    return message


def translate_value(value: Any, language: str | None = None) -> Any:
    """Translate string leaves in nested API/event payloads without changing keys or codes."""
    if isinstance(value, str):
        return translate(value, language)
    if isinstance(value, list):
        return [translate_value(item, language) for item in value]
    if isinstance(value, tuple):
        return tuple(translate_value(item, language) for item in value)
    if isinstance(value, dict):
        protected_keys = {
            "name",
            "title",
            "package",
            "output",
            "apk",
            "host",
            "hosts",
            "path",
            "url",
            "input",
            "filename",
            "directory",
        }
        return {
            key: item if isinstance(key, str) and key.casefold() in protected_keys else translate_value(item, language)
            for key, item in value.items()
        }
    return value


class _LocalizedStream:
    """Translate text output while preserving structured JSON output semantics."""
    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def write(self, value: str) -> int:
        if get_language() == "en" or not value:
            return self._stream.write(value)
        output: list[str] = []
        for line in value.splitlines(keepends=True):
            stripped = line.rstrip("\r\n")
            newline = line[len(stripped):]
            if stripped.startswith(("{", "[")):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError:
                    output.append(translate(line))
                else:
                    output.append(json.dumps(translate_value(parsed), ensure_ascii=False, separators=(",", ":")) + newline)
            else:
                output.append(translate(line))
        return self._stream.write("".join(output))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


def ensure_utf8_streams() -> None:
    """Request UTF-8 output where supported without breaking wrapped streams."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue


@contextmanager
def localized_streams() -> Iterator[None]:
    """Translate CLI output in place and restore streams even when argparse exits."""
    stdout, stderr = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _LocalizedStream(stdout), _LocalizedStream(stderr)
    try:
        yield
    finally:
        sys.stdout, sys.stderr = stdout, stderr

# argparse's built-in labels are translated as complete units before formatting.
EN.update({
    "Description": "Description",
    "Canvas HTML to Android APK converter": "Canvas HTML to Android APK converter",
    "Output language (en or ko)": "Output language (en or ko)",
    "usage: ": "usage: ",
    "positional arguments": "positional arguments",
    "options": "options",
    "show this help message and exit": "show this help message and exit",
    "An API-key placeholder was detected; configure secrets outside the HTML.": "An API-key placeholder was detected; configure secrets outside the HTML.",
    "A key-shaped value was detected in page content; the value is omitted from this report.": "A key-shaped value was detected in page content; the value is omitted from this report.",
    "The page requests an API key; user-entered secrets may be exposed to page scripts.": "The page requests an API key; user-entered secrets may be exposed to page scripts.",
    "The page references a local file that is not embedded in the HTML.": "The page references a local file that is not embedded in the HTML.",
    "The page loads executable or style resources from a recognized CDN.": "The page loads executable or style resources from a recognized CDN.",
    "The interactive surface appears keyboard-only; no pointer or touch control was detected.": "The interactive surface appears keyboard-only; no pointer or touch control was detected.",
    "Fixed-width layout detected.": "Fixed-width layout detected.",
})
KO.update({
    "Description": "설명",
    "Canvas HTML to Android APK converter": "Canvas HTML을 Android APK로 변환하는 도구",
    "Output language (en or ko)": "출력 언어 (en 또는 ko)",
    "usage: ": "사용법: ",
    "positional arguments": "위치 인수",
    "options": "옵션",
    "show this help message and exit": "도움말을 표시하고 종료합니다",
    "An API-key placeholder was detected; configure secrets outside the HTML.": "HTML 안에서 API 키 자리표시자를 찾았습니다. 비밀값은 HTML 밖에서 설정하세요.",
    "A key-shaped value was detected in page content; the value is omitted from this report.": "페이지 내용에서 API 키 형식의 값을 찾았습니다. 값은 이 보고서에 포함하지 않습니다.",
    "The page requests an API key; user-entered secrets may be exposed to page scripts.": "페이지가 API 키 입력을 요청합니다. 입력한 비밀값이 페이지 스크립트에 노출될 수 있습니다.",
    "The page references a local file that is not embedded in the HTML.": "페이지가 HTML에 포함되지 않은 로컬 파일을 참조합니다.",
    "The page loads executable or style resources from a recognized CDN.": "페이지가 확인된 CDN에서 실행 파일 또는 스타일 리소스를 불러옵니다.",
    "The interactive surface appears keyboard-only; no pointer or touch control was detected.": "대화형 영역은 키보드만 사용하는 것으로 보이며 포인터·터치 조작은 감지되지 않았습니다.",
    "Fixed-width layout detected.": "고정 너비 레이아웃이 감지되었습니다.",
})

_TEMPLATE_TRANSLATIONS = tuple(
    (source, translated, _template_pattern(source))
    for source, translated in sorted(
        (
            (source, translated)
            for source, translated in KO.items()
            if translated != source and "{" in source
        ),
        key=lambda item: _template_specificity(item[0]),
        reverse=True,
    )
)
_PREFIX_TRANSLATIONS = tuple(
    sorted(
        (
            (source, translated)
            for source, translated in KO.items()
            if translated != source and "{" not in source and source.endswith((" ", ":", "="))
        ),
        key=lambda item: len(item[0]),
        reverse=True,
    )
)
