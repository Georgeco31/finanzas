"""Agno's tool/provider exceptions may contain inputs or results. Keep private logs generic."""
import logging

class PrivateLogFilter(logging.Filter):
    def filter(self,record):
        if record.levelno<logging.WARNING: return False
        record.msg='Private AgentOS operation warning' if record.levelno==logging.WARNING else 'Private AgentOS operation failed'
        record.args=();record.exc_info=None;record.exc_text=None;record.stack_info=None
        return True

def install_private_logging():
    # Initialize Agno's own logger class before looking up logger names.
    from agno.utils import log as native_logging
    policy=PrivateLogFilter()
    for name in ['agno','agno-team','agno-workflow']:
        logger=logging.getLogger(name)
        if not any(isinstance(f,PrivateLogFilter) for f in logger.filters): logger.addFilter(policy)
        for handler in logger.handlers:
            if not any(isinstance(f,PrivateLogFilter) for f in handler.filters): handler.addFilter(policy)
