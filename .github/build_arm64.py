"""Publish the project's verified Buildx plan without running the Spark GPU smoke test."""
import json
import os
from pathlib import Path
import shlex
import subprocess


def publish_command(plan, jobs, repo, sha, metadata):
    args = shlex.split(plan.splitlines()[0])
    if (args[:5] != ['docker', 'buildx', 'build', '--platform', 'linux/arm64']
            or args.count('--load') != 1 or f'DEPLOYMENT_COMMIT={sha}' not in args):
        raise ValueError('Unexpected Buildx plan or deployment revision')
    if jobs not in ('1', '2', '4', '8'):
        raise ValueError('Invalid compile job count')
    for key in ('VLLM_COMPILE_JOBS', 'TILELANG_COMPILE_JOBS', 'NCCL_COMPILE_JOBS', 'VLLM_NVCC_THREADS'):
        index, = [i for i, arg in enumerate(args) if arg.startswith(key + '=')]
        count = {'NCCL_COMPILE_JOBS': min(int(jobs), 4), 'VLLM_NVCC_THREADS': 1}.get(key, jobs)
        args[index] = f'{key}={count}'
    if any('MemAvailable' in arg for arg in args):
        raise ValueError('Unresolved compile job count')
    index = args.index('--tag') + 1
    local = args[index]
    name = 'ghcr.io/' + repo.lower()
    args[index] = name + ':' + local.split(':')[-1]
    args[args.index('--load')] = '--push'
    args[-1:-1] = [
        '--tag', f'{name}:sha-{sha}', '--metadata-file', str(metadata),
        '--label', f'org.opencontainers.image.source=https://github.com/{repo}',
        '--label', f'org.opencontainers.image.revision={sha}',
    ]
    return args, name, local


def main():
    temp = Path(os.environ['RUNNER_TEMP'])
    metadata = temp / 'build-metadata.json'
    args, name, local = publish_command(
        (temp / 'plan').read_text(), os.environ['COMPILE_JOBS'],
        os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_SHA'], metadata)
    subprocess.run(args, check=True)
    digest = json.loads(metadata.read_text())['containerimage.digest']
    ref = f'{name}@{digest}'
    subprocess.run(['docker', 'buildx', 'imagetools', 'inspect', ref], check=True)
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as out:
        print(f'## ARM64 image `{ref}`\n\nGPU validation pending on a Spark.\n\n'
              f'```sh\ndocker pull --platform linux/arm64 {ref}\n'
              f'docker tag {ref} {local}\ndocker save -o spark-arm64.tar {local}\n```', file=out)


if __name__ == '__main__':
    main()
