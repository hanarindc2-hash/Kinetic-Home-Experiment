# kinetic-home 공개 이미지 파인튜닝 실습

이 실습은 `feature/ai-vision` 브랜치의 기존 학습 명령을 쓴다. 본인이 촬영한 사진은 필요 없다. 저장소에서 말하는 `custom`은 학습용으로 등록한 클래스와 경로를 가리킨다. 이 예제에서는 Open Images의 공개 사진과 공개 박스만 사용한다.

## 실행

Ubuntu에서 기존 YOLO 가상환경을 활성화한다. ZIP을 풀면 생기는 `oi3` 폴더를 프로젝트 루트에 두거나 아래 파일 경로를 그에 맞게 바꾼다. 데이터, 설정, 실험 결과를 Git에 올릴 필요는 없다.

```bash
cd ~/kinetic-home
python oi3/prepare.py --dry-run
python oi3/prepare.py
python -m ai.scripts.vision.train_yolo --config oi3/smoke.yaml --download-weights
```

- 준비 단계에 Python 3.10 이상, Pillow, PyYAML과 인터넷 연결이 필요하다. 학습은 기존 프로젝트의 PyTorch와 Ultralytics를 사용한다.
- `--dry-run`은 등록된 경로, 기존 파일과 CSV를 검사한다. 사진은 받지 않는다.
- 준비 스크립트는 공식 이미지 저장소에서 360장(약 96 MB)을 내려받고 images.sha256과 대조한 뒤 YOLO 라벨을 생성한다. 전송이 끊기면 같은 명령을 다시 실행한다. 네트워크가 불안정하면 `--workers 2`를 지정한다.
- 출력 위치는 `ai/datasets/vision/custom/kinetic-home/` 아래의 `images/train`, `images/val`, `labels/train`, `labels/val`이다. 다른 데이터가 있으면 중단한다. 기존 YAML, 학습 코드, 평가용 벤치마크와 test 폴더는 그대로 둔다.
- 가중치가 이미 있으면 `--download-weights`를 생략할 수 있다. 학습 없이 설정만 검사하려면 가중치를 준비한 후 `--download-weights` 대신 `--check`를 쓴다.

## 10 epoch 실험

```bash
python -m ai.scripts.vision.train_yolo --config oi3/finetune.yaml --download-weights
```

이 명령은 원래의 YOLO26n 사전학습 가중치에서 새로 시작한다. 1 epoch 결과를 이어서 학습하지 않는다. 640에서 GPU 메모리가 부족하면 finetune.yaml의 batch를 4에서 2로 낮춘다. `ai/experiments/vision/oi3_finetune_*/weights/best.pt` 또는 터미널의 마지막 best 경로에서 결과를 찾는다.

## 데이터 구성과 해석

| 출력 ID | 이름 | Open Images 원본 | train 사진 / 박스 | val 사진 / 박스 |
|---|---|---|---:|---:|
| 0 | bag | Backpack, Handbag | 100 / 154 | 20 / 25 |
| 1 | watch | Watch | 100 / 138 | 20 / 21 |
| 2 | glasses | Glasses | 100 / 138 | 20 / 21 |

공식 train 주석 앞 128 MiB에서 마지막 불완전한 이미지 그룹을 버리고, 공식 validation 주석 전체에서 별도로 후보를 골랐다. Confidence 1인 박스를 사용하고, 대상에 집단·그림·내부 표시나 잘못된 좌표가 포함된 사진을 제외했다. 세 출력 클래스 중 한 종류에만 주석이 있는 사진을 뽑았고 해당 종류의 박스는 모두 남겼다. 난수 시드는 42다. 재현할 때는 동봉된 boxes.csv가 기준이다. 사진 속 다른 대상의 주석이 빠져 있을 수 있다.

평가 표본이 작고 대상이 있는 사진만 골랐다. 선반 위의 작은 안경이나 시계, 빈 선반, 여러 소지품이 겹치는 장면의 성능은 따로 확인해야 한다. 본인 촬영분을 수집하면 공개 이미지와 출처를 구분하고, 독립적인 현장 테스트 세트를 유지한다. 기존 COCO 80클래스 평가 설정은 이 3클래스 가중치와 호환되지 않는다.

## 데이터 출처

- [Open Images](https://storage.googleapis.com/openimages/web/download_v7.html), Google LLC. [박스 주석 CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 원본에서 행과 열을 선별하고 split 열을 추가했다. 스크립트에서 클래스 통합과 YOLO 좌표 변환을 수행한다.
- [Train boxes](https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv) · [Validation boxes](https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv) · [클래스 목록](https://storage.googleapis.com/openimages/v5/class-descriptions-boxable.csv)
- 사진은 ZIP에 포함하지 않는다. 실행 시 [CVDF](https://github.com/cvdfoundation/open-images-dataset)에서 내려받는다. 사진별 정보는 [Open Images 안내](https://storage.googleapis.com/openimages/web/factsfigures_v7.html)와 원저작자 정보를 확인한다.

## 동봉한 실행 결과

`example/best.pt`는 Ultralytics YOLO26n 사전학습 가중치에서 출발해 smoke.yaml로 1 epoch를 돌린 결과다. 학습과 저장이 제대로 되는지 확인하는 용도다. 학습 시 이 파일을 불러오지 않아도 된다. `example/results.csv`에는 이 실행에서 기록한 손실과 검증 지표가 들어 있다. CPU 환경에서 Python 3.12, PyTorch 2.8.0+cpu, Ultralytics 8.4.240을 사용했다. 10 epoch 설정은 입력 검사만 진행했다.

사전학습 모델과 학습 코드의 출처는 [Ultralytics YOLO26](https://github.com/ultralytics/ultralytics)이다. [라이선스 안내](https://www.ultralytics.com/license)를 참고한다.
