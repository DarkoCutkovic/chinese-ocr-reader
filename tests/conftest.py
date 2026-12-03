"""Keep every test invocation, including a single test file, out of personal data."""
import os
import tempfile

_test_data = tempfile.TemporaryDirectory(prefix='panel-tests-')
os.environ['READER_DATA'] = _test_data.name
os.environ['READER_PASSWORD'] = ''
os.environ['READER_SECURE_COOKIE'] = '0'
