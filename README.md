# jupyter-portal-k3s-deploy

k3s에서 사용자가 로그인 후 자기 JupyterLab 컨테이너를 요청하고 회수하는 웹 포털입니다.
[JupyterHub](https://z2jh.jupyter.org) 공식 Helm 차트에 설정, 한국어 홈 화면, 관리자 계정 자동 생성을 더했습니다.

| 요구 기능 | 제공 방식 | 위치 |
|---|---|---|
| 가입, 로그인 | NativeAuthenticator (관리자 승인제) | `/jupyter/hub/signup`, `/jupyter/hub/login` |
| Jupyter 요청, 접속 URL | JupyterHub + 홈 화면(`templates/home.html`) | `/jupyter/hub/home` → `/jupyter/user/<이름>/` |
| 사용 취소(컨테이너 회수) | 〃 | `/jupyter/hub/home` |
| 관리자: 사용 현황, 강제 회수 | JupyterHub 관리자 화면 (`only active servers`, `Stop Server`) | `/jupyter/hub/admin` |
| 관리자: 가입 승인, 비밀번호 재설정 | NativeAuthenticator | `/jupyter/hub/authorize` |

Kubeflow는 구성 요소가 많아 단일 노드에 부담이 크고, 필요한 기능이 모두 JupyterHub에 있어 쓰지 않았습니다.

## 배포

`kubectl`과 `helm`이 있는 k3s 서버에서 실행합니다. 다시 실행하면 변경된 설정만 반영됩니다.

```bash
./scripts/build-image.sh       # 노트북 이미지 빌드, k3s에 임포트 (약 1~2분)
./scripts/set-datasources.sh   # WarehousePG, MinIO 계정 입력 → Secret
./scripts/deploy.sh
kubectl -n jupyter get secret jupyter-portal-admin -o jsonpath='{.data.password}' | base64 -d; echo   # admin 초기 비밀번호
./scripts/e2e_test.py      # 임시 사용자로 전체 흐름 확인 (약 30초)
```

`https://<서버 주소>/jupyter` 로 접속합니다. 호스트 이름을 제한하지 않아 다른 주소로도 열립니다. Traefik의 자체 서명 인증서라 브라우저 경고가 나옵니다.
Secret의 비밀번호는 계정을 처음 만들 때만 쓰입니다. 화면에서 바꾸면 Secret과 달라지고, `e2e_test.py`의 관리자 로그인도 실패합니다.

### 데이터 소스 주소

`helm/values.yaml`의 `192.0.2.x`는 예시 주소입니다. 실제 주소는 `helm/values.local.yaml`에 적으면 `deploy.sh`가 덮어씁니다(git에는 올라가지 않음).

```yaml
singleuser:
  extraEnv:
    PGHOST: <WarehousePG IP>
    AWS_ENDPOINT_URL: http://<MinIO IP>:9000
  networkPolicy:
    egress:   # 목록 전체가 교체되므로 둘 다 적습니다
      - to: [{ipBlock: {cidr: <WarehousePG IP>/32}}]
        ports: [{port: 5432, protocol: TCP}]
      - to: [{ipBlock: {cidr: <MinIO IP>/32}}]
        ports: [{port: 9000, protocol: TCP}]
```

## 동작과 설정 (`helm/values.yaml`)

- **자원**: 컨테이너당 최대 CPU 2, 메모리 2G. 동시에 최대 3개(`activeServerLimit`).
- **파일**: 사용자별 PVC(`/home/jovyan`)는 회수해도 남고, 관리자가 사용자를 삭제하면 함께 지워집니다. local-path는 10Gi 용량을 강제하지 않습니다.
- **자동 회수**: 8시간 동안 활동이 없으면 회수합니다(`cull.timeout`, 초 단위). 파일은 남습니다.
- **네트워크**: 인터넷과 WarehousePG(`192.0.2.10:5432`), MinIO API(`192.0.2.20:9000`)만 열려 있고 다른 사설 IP는 막혀 있습니다. 대상은 `singleuser.networkPolicy.egress`에 추가합니다.
- **관리자 권한**: 컨테이너를 보고 멈출 수 있지만 남의 노트북은 열 수 없습니다(`admin_access: false`). 그래서 관리자 화면의 `Access Server`는 거부됩니다.
- **노트북 이미지**: `scipy-notebook:hub-5.5.1`에 `psycopg2`, `boto3`를 더했습니다(`image/Dockerfile`). 허브(5.5.x)와 버전을 맞춘 것이므로 차트를 올릴 때 함께 올립니다.

## 노트북에서 데이터 접속

접속 정보가 환경 변수로 들어 있어 코드에 비밀번호를 쓰지 않습니다.

```python
import pandas as pd, sqlalchemy as sa, boto3
pd.read_sql("select version()", sa.create_engine("postgresql+psycopg2://"))   # WarehousePG
[b["Name"] for b in boto3.client("s3").list_buckets()["Buckets"]]              # MinIO
```

**주의**: 모든 사용자가 같은 계정을 쓰고, 노트북에서 그 비밀번호를 볼 수 있습니다. 데모가 아니라면 권한이 제한된 계정으로 바꾸세요
(`set-datasources.sh` 재실행 후 컨테이너를 다시 요청하면 적용).

## 제거

```bash
./scripts/uninstall.sh           # 계정과 파일(PVC)은 보존, deploy.sh로 복구
./scripts/uninstall.sh --purge   # 모두 삭제
```
