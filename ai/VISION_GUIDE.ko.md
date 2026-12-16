# Kinetic Home Vision 수정본 사용 가이드

기준은 `feature/ai-vision`의 `e5e0450`이다. 작업 파일과 패치는 같은 변경을 담는다. 한 가지 방법만 적용한다. 가중치와 원본 데이터는 포함하지 않는다.

## 1. 적용과 되돌리기

저장소 루트에서 아래 명령으로 적용 가능 여부를 확인한다. 기존 수정 사항이 있다면 먼저 변경 내역을 따로 보존한다. PATCH는 패치 파일의 실제 위치로 맞춘다.

```bash
cd ~/kinetic-home
PATCH="$HOME/Downloads/kinetic-vision-e5e0450/vision-e5e0450.patch"
git status --short --branch
git apply --stat "$PATCH"
git apply --check "$PATCH"
```

검사가 성공한 경우에만 다음 명령으로 적용한다. 커밋과 스테이징은 수행하지 않는다. 새 파일은 git diff에 표시되지 않으므로 git status도 확인한다.

```bash
git apply "$PATCH"
git status --short
git diff --check
```

적용을 취소하려면 수정본을 적용한 뒤 별도로 편집한 내용이 있는지 먼저 확인한다. 아래 두 명령은 패치의 변경만 되돌린다. 실험 결과, 변환 데이터, 가중치, 가상환경은 남는다.

```bash
git apply --reverse --check "$PATCH" && git apply --reverse "$PATCH"
```

## 2. 환경 및 단위 테스트

이미 검토한 가상환경에서는 재설치 없이 먼저 테스트한다.

```bash
source ~/.venvs/imx311-clean/bin/activate
python -m unittest discover -s tests -p 'test_vision.py' -v -b
```

새 환경을 구성할 때는 저장소 루트에서 `conda env create -n kinetic-vision -f environment.yml`과 `conda activate kinetic-vision`을 사용한다. Python 3.11 환경이 이미 있으면 `python -m pip install -r ai/requirements-vision.txt`도 가능하다. CUDA를 쓰려면 해당 시스템에 맞는 torch와 torchvision 빌드를 선택한다. 이미 onnxruntime-gpu가 설치된 환경에 CPU용 onnxruntime을 중복 설치하지 않는다. 이 명세는 기존 가상환경을 바탕으로 작성했으며 새 환경에서의 설치는 별도로 검증해야 한다.

```bash
python -c "import torch,ultralytics; print(torch.__version__, ultralytics.__version__, torch.cuda.is_available())"
```

## 3. 최초 추론과 COCO 평가

기본 경로는 `ai/models/yolo26n.pt`이다. 신뢰하는 로컬 체크포인트가 있다면 각 실행에 `--model /절대경로/yolo26n.pt`를 붙인다. 가중치가 없고 다운로드를 원하면 최초 추론에만 `--download-weights`를 지정한다. 이 옵션은 기본 YOLO26n 경로에만 적용된다. 원본 HomeObjects 검증 이미지가 필요하다. 다운로드 또는 모델 실행을 원하지 않으면 아래 첫 명령은 건너뛴다.

```bash
python -m ai.scripts.vision.predict_yolo --download-weights
python -m ai.scripts.vision.evaluation_yolo --dataset coco --check
python -m ai.scripts.vision.evaluation_yolo --dataset coco
```

- `--check`는 설정, 입력 경로, 장치, 가중치 파일 존재 및 크기를 확인한다. 실제 모델 로딩과 클래스 대조는 본 실행에서 진행한다. 다운로드와 실험 결과 저장은 하지 않는다.
- `--device auto`는 CUDA 0을 사용할 수 있으면 선택하고 나머지 환경에서는 CPU를 쓴다. `--device cpu`, `--device 0`으로 지정할 수 있다.
- 단일 추론은 `--source 실제이미지.jpg`를 사용한다. 기존 `data/images/test.jpg`는 0바이트다. 기본 추론은 HomeObjects 검증 폴더 전체를 순차 처리한다. 결과 클래스 ID는 모델 기준이다.
- COCO에는 `ai/datasets/vision/external/coco/{images,labels}/val2017`이 필요하다. 라벨이 없는 48장을 확인하려면 기존 `external/coco2017labels.zip` 또는 `external/coco/annotations/instances_val2017.json`을 유지한다. JSON은 누락 검증에 사용한다. 평가는 YOLO TXT 기반이며 공식 COCO 서버 점수와 구분한다.
- 설정 파일의 상대 경로는 저장소 루트를 기준으로 해석한다. Ultralytics에 직접 템플릿을 전달하면 이 절차를 건너뛴다. 제공한 스크립트를 사용한다. 파일 직접 실행도 지원한다. 예를 들어 `python ai/scripts/vision/evaluation_yolo.py --check`를 사용할 수 있다.

## 4. 데이터 변환과 평가

원본 파일은 읽고, 선택된 이미지 복사본과 변환 라벨을 새 위치에 쓴다. `--dry-run`은 생성 없이 수량만 표시한다. 같은 경로에 결과가 이미 있으면 덮어쓰지 않는다. 재생성할 때는 이전 결과 디렉토리 전체를 별도 위치에 보관한 뒤 다시 실행한다.

### HomeObjects

```bash
python -m ai.scripts.vision.prepare_benchmarks homeobjects --dry-run
python -m ai.scripts.vision.prepare_benchmarks homeobjects
python -m ai.scripts.vision.evaluation_yolo --dataset homeobjects --check
python -m ai.scripts.vision.evaluation_yolo --dataset homeobjects
```

입력은 `external/homeobject-3k/HomeObjects-3K.yaml`, `images/val`, `labels/val`이며 출력은 `benchmarks/indoor/homeobjects`다. 두 경로의 기준은 `ai/datasets/vision`이다. 원본 YAML의 클래스 이름을 읽어 COCO ID로 변환한다.

| 원본 | COCO 이름 | ID |
|---|---|---|
| chair | chair | 56 |
| sofa | couch | 57 |
| potted plant | potted plant | 58 |
| bed | bed | 59 |
| tv | tv | 62 |
| laptop | laptop | 63 |

모든 검증 이미지를 유지하고 위 6개 범주만 평가한다. table과 dining table의 범위가 달라 table은 제외했다. lamp, wardrobe, window, door, photo frame도 제외했다. 현재 파일에서는 403장, 1,677개 객체가 남았다. laptop은 6개뿐이라 해당 클래스 수치는 표본 부족에 주의한다.

### Open Images

```bash
python -m ai.scripts.vision.prepare_benchmarks openimages --open-class chair --dry-run
python -m ai.scripts.vision.prepare_benchmarks openimages --open-class chair
python -m ai.scripts.vision.evaluation_yolo --dataset openimages --open-class chair
```

입력은 `external/open-images/open-images-v7/validation`의 `data`, `metadata/classes.csv`, `labels/detections.csv`다. 출력은 `benchmarks/indoor/open-images/<COCO ID>`다. 설정한 대응표는 `ai/configs/vision/mapping.yaml`에 있다. 다른 클래스도 준비와 평가에 같은 COCO 이름을 지정한다. 예를 들어 `--open-class book`을 쓴다.

대상 클래스가 표기된 이미지만 포함한다. 해당 클래스에 Confidence가 1이 아니거나 IsGroupOf, IsDepiction, IsInside가 0이 아닌 행이 있으면 이미지 전체를 제외한다. 가림과 잘림은 유지한다. 원본 클래스 계층 확장이나 공식 그룹 평가 규칙은 구현하지 않았다. 현재 chair는 원본 1,000장 중 33장, 83박스다. **양성 이미지로 제한한 탐색적 실험이다. 음성 이미지 오탐률, 전체 Open Images 성능, 공식 벤치마크 점수로 해석하지 않는다.** COCO와 HomeObjects의 집계 점수와도 직접 비교할 수 없다.

## 5. 커스텀 학습, 테스트, ONNX

`ai/datasets/vision/custom/kinetic-home` 아래에 `images/{train,val,test}` 및 `labels/{train,val,test}`를 준비한다. 라벨은 이미지와 같은 파일명의 TXT로 두고 배경으로 확인된 이미지에는 빈 TXT를 둔다. 클래스는 기존 정의인 bag 0, watch 1, glasses 2다. 학습과 검증, 테스트 간 중복 여부는 별도로 확인한다.

```bash
python -m ai.scripts.vision.train_yolo --check
python -m ai.scripts.vision.train_yolo
```

학습 출력의 best 경로를 아래 BEST에 지정한다. 임의로 최근 모델을 선택하지 않는다. 커스텀 데이터가 없는 현재 저장소에서는 아래 단계는 준비 후 실행한다.

```bash
BEST="ai/experiments/vision/train_yolo_실행시각/weights/best.pt"
python -m ai.scripts.vision.evaluation_yolo --dataset custom --split test --model "$BEST"
python -m ai.scripts.vision.predict_yolo --model "$BEST" --source ai/datasets/vision/custom/kinetic-home/images/test
python -m ai.scripts.vision.export_yolo --model "$BEST" --device cpu
```

ONNX는 임시 폴더에 가중치를 복사해 변환한 뒤 형식 검사를 거쳐 `ai/exports/vision` 아래 실행 폴더에 보관한다. 로그 마지막의 result.json 경로를 사용한다.

## 6. 실험 결과와 변경 영향

- 기본 실행 결과는 `ai/experiments/vision/<이름>_<UTC 시각>`에 저장한다. run.json에는 설정, 실행 환경, 가중치 해시, Git HEAD와 데이터 수량이 기록된다. 미커밋 변경은 HEAD에 반영되지 않으므로 사용한 패치도 보관한다.
- 평가 폴더의 metrics.json에는 대상, 클래스별 객체 수, 정밀도, 재현율, mAP와 시간 지표가 포함된다. estimated_fps는 전처리, 모델, 후처리 시간에 기반한 추정치다. 카메라 입력과 파일 저장 시간은 포함하지 않는다.
- 실행 전 검사 실패는 터미널에 표시된다. 실행 폴더와 run.json이 만들어진 뒤의 모델 처리 실패는 error.json에 기록된다. Ultralytics가 데이터 옆에 라벨 캐시를 만들 수 있다.
- 기존 Python 호출부 중 predict_model은 결과 리스트 대신 이미지 및 박스 개수를 반환한다. export_model은 가중치 경로, 설정, 출력 폴더를 받는다. load_model에는 가중치 경로를 명시한다. 각 main 함수는 CLI 요약을 반환한다. 외부 코드가 예전 반환값을 사용했다면 점검한다.
- 검증 범위는 CPU 실행 흐름과 데이터 연결이다. 실제 사전학습 가중치 다운로드, GPU 성능, 실물 시스템, 신규 Conda 설치는 검증하지 않았다. 데모 노트북과 연구 문서는 이 패치 범위에서 제외했다.
