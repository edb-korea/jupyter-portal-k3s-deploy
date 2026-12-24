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
./scripts/deploy.sh
kubectl -n jupyter get secret jupyter-portal-admin -o jsonpath='{.data.password}' | base64 -d; echo   # admin 초기 비밀번호
./scripts/e2e_test.py      # 임시 사용자로 전체 흐름 확인 (약 30초)
```

`https://<서버 주소>/jupyter` 로 접속합니다. Traefik의 자체 서명 인증서라 브라우저 경고가 나옵니다.
Secret의 비밀번호는 계정을 처음 만들 때만 쓰입니다. 화면에서 바꾸면 Secret과 달라지고, `e2e_test.py`의 관리자 로그인도 실패합니다.

## 동작과 설정 (`helm/values.yaml`)

- **자원**: 컨테이너당 최대 CPU 2, 메모리 2G. 동시에 최대 6개(`activeServerLimit`).
- **파일**: 사용자별 PVC(`/home/jovyan`)는 회수해도 남고, 관리자가 사용자를 삭제하면 함께 지워집니다. local-path는 10Gi 용량을 강제하지 않습니다.
- **자동 회수**: 꺼져 있습니다. `cull.enabled: true`면 8시간 유휴 컨테이너를 회수합니다.
- **네트워크**: 노트북에서 인터넷은 되지만 사설 IP(같은 서버의 DB, MinIO, Airflow 등)는 막혀 있습니다. 필요한 곳만 여는 예:

  ```yaml
  singleuser:
    networkPolicy:
      egress:
        - to: [{ipBlock: {cidr: 192.0.2.20/32}}]
          ports: [{port: 5444, protocol: TCP}]
  ```
- **관리자 권한**: 컨테이너를 보고 멈출 수 있지만 남의 노트북은 열 수 없습니다(`admin_access: false`). 그래서 관리자 화면의 `Access Server`는 거부됩니다.
- **노트북 이미지**: `quay.io/jupyter/scipy-notebook:hub-5.5.1`. 허브(5.5.x)와 버전을 맞춘 것이므로 차트를 올릴 때 함께 올립니다.

## 제거

```bash
./scripts/uninstall.sh           # 계정과 파일(PVC)은 보존, deploy.sh로 복구
./scripts/uninstall.sh --purge   # 모두 삭제
```
