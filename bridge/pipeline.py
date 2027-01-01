"""Single user workflow: no agent, network service or model credentials needed."""
import argparse
import json
import sys
import time
from service import Service, require


def run_pipeline(svc, filename, emit, *, interval=5, timeout=7200, source_sha=None):
    require(svc.doctor()['ready'], 'Run nx_doctor and correct the local installation first')

    def finish(tool, value, expected=None):
        row = svc.submit(tool, value, expected_sha=expected)
        jid = row['job_id']
        end = time.monotonic() + timeout
        previous = None
        while True:
            marker = (row['state'], row.get('phase'), row.get('display'))
            if marker != previous:
                emit(row)
                previous = marker
            if row['state'] == 'done':
                return jid, row['result']
            if row['state'] not in ('queued', 'running'):
                raise RuntimeError(f'{tool} failed: {jid}. Inspect the job log; stopped.')
            if time.monotonic() >= end:
                raise TimeoutError(f'Wait expired. Job not cancelled: nx_status {jid}')
            time.sleep(interval)
            row = svc.status(jid)

    _, plan = finish('nx_plan', filename, source_sha)
    # Bind the queued build to this exact preflight, including concurrent submissions.
    program, built = finish('nx_program', filename, plan['input_sha256'])
    require(svc.lookup(program)['sha'] == plan['input_sha256'], 'Input changed after planning')
    require(built['screen_passed'], 'Program did not pass screening')
    for tool in ('nx_simulate', 'nx_verify'):
        _, check = finish(tool, program)
        require(check['sha256'] == built['sha256'], 'Check refers to a different output')
        if tool == 'nx_simulate':
            require(check['screen_passed'], 'Simulation did not pass screening')
    return finish('nx_export', program)[1]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config')
    parser.add_argument('filename', help='One .prt filename in the local inbox')
    args = parser.parse_args()
    try:
        run_pipeline(Service(args.config), args.filename,
                     lambda row: print(json.dumps(row, ensure_ascii=False), flush=True))
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
