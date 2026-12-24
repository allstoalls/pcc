"""What asyncio reports: the "asyncio" logger.

A program that has not imported logging has not configured it either. For it,
logging would print a warning or an error, with its traceback, on standard
error, so that is written here without the module.
"""

import sys
import traceback


class _Reports:
    def warning(self, message, *args, **options):
        self._report('warning', message, args, options)

    def error(self, message, *args, **options):
        self._report('error', message, args, options)

    def debug(self, message, *args, **options):
        self._report('debug', message, args, options)

    def info(self, message, *args, **options):
        self._report('info', message, args, options)

    def _report(self, level, message, args, options):
        logging = sys.modules.get('logging')
        if logging is not None:
            getattr(logging.getLogger('asyncio'), level)(message, *args, **options)
            return
        if level in ('debug', 'info'):
            return
        text = message % args if args else message
        error = options.get('exc_info')
        if error:
            if isinstance(error, tuple):
                error = error[1]
            elif not isinstance(error, BaseException):
                error = sys.exception()
            if error is not None:
                text += '\n' + ''.join(traceback.format_exception(error)).rstrip('\n')
        if sys.stderr is not None:
            sys.stderr.write(text + '\n')
            sys.stderr.flush()


logger = _Reports()
