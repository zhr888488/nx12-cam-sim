"""Keep interactive NX and every journal on the same local language."""
import os


def nx_language():
    # A local override is useful when a client was started with a stale locale.
    return (os.environ.get('NX12_CAM_LANG', '').strip() or
            os.environ.get('UGII_LANG', '').strip() or 'simpl_chinese')


def nx_env(**options):
    # Do not write back to the running client, registry or other NX sessions.
    return dict(os.environ, UGII_LANG=nx_language(), **options)
