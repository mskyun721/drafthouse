# draw.io 원본 쓰기

- 쓰는 경우: 배치가 뜻을 갖는 구성도, 편집 도구에서 사람이 고쳐야 하는 그림. 그 밖에는 mermaid
- 파일 확장자는 `.drawio`. 압축하지 않은 XML 로 쓰고 페이지는 하나 (첫 페이지만 렌더·검사)
- 이미 있는 mermaid `flowchart` 원본을 편집 도구에서 고쳐야 하면 새로 쓰지 말고 `domyeon convert <원본.mmd>` 로 변환
  - 요소 식별자가 그대로 유지되어 `figure.json` 의 `elements` 를 고칠 필요 없음
  - 변환 뒤 `domyeon render <원본.drawio>` 와 `domyeon check` 를 다시 실행하고 그림을 확인
  - 원래 `.mmd` 는 남으므로 더 쓰지 않으면 지움. `erDiagram` 은 변환 대상이 아님

## 뼈대

```xml
<mxfile>
  <diagram name="주문 시스템">
    <mxGraphModel>
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        <mxCell id="title" value="주문 시스템 구성" style="text;html=1;fontSize=16;" vertex="1" parent="1">
          <mxGeometry x="40" y="20" width="300" height="30" as="geometry"/>
        </mxCell>
        <mxCell id="system" value="주문 시스템" style="swimlane;startSize=30;" vertex="1" parent="1">
          <mxGeometry x="200" y="80" width="420" height="160" as="geometry"/>
        </mxCell>
        <mxCell id="api" value="API" style="rounded=0;whiteSpace=wrap;html=1;" vertex="1" parent="system">
          <mxGeometry x="30" y="60" width="140" height="60" as="geometry"/>
        </mxCell>
        <mxCell id="db" value="DB" style="shape=cylinder3;whiteSpace=wrap;html=1;" vertex="1" parent="system">
          <mxGeometry x="250" y="50" width="120" height="80" as="geometry"/>
        </mxCell>
        <mxCell id="api-db" value="조회 SQL" style="edgeStyle=orthogonalEdgeStyle;endArrow=classic;html=1;" edge="1" parent="1" source="api" target="db">
          <mxGeometry relative="1" as="geometry"/>
        </mxCell>
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
```

## 규칙

- 요소 셀의 `id` 를 뜻이 있는 고정 식별자로 직접 적음. `figure.json` 의 `elements[].id` 와 같게 씀
- 제목: `id="title"` 인 글자 셀. 범례: `id="legend"` 인 묶음 셀과 그 자식 셀. 둘 다 요소 수와 점검에서 빠짐
- 묶음(경계): `style` 에 `swimlane` 이나 `container=1` 을 넣고 안의 요소는 `parent` 를 묶음 식별자로 지정. 자식의 좌표는 묶음 기준
- 모양

| `style` | 뜻 |
|---|---|
| `ellipse` | 시작·끝 |
| `rounded=1;arcSize=50` | 시작·끝 (mermaid 에서 변환한 원본의 모양) |
| `rhombus` | 판단 |
| `text` | 설명 글자 (요소로 세지 않음) |
| 그 밖 | 단계, 구성요소 |

- 선: `edge="1"` 에 `source` 와 `target` 을 모두 지정. 한쪽이 비면 `check` 가 오류로 보고
- 선의 글자는 `value` 에 "동사 + 수단" 으로 적음
- 화살표는 끝에만 (`endArrow=classic`). `startArrow` 를 함께 쓰거나 `endArrow=none` 으로 두지 않음. 점선은 `dashed=1`

## 선과 배치

- 선이 글자, 도형, 묶음 테두리와 겹치지 않음
- 직교 경로(`edgeStyle=orthogonalEdgeStyle`)를 쓰고 불필요한 교차를 피함
- 같은 종류의 요소는 같은 크기, 격자에 맞춘 좌표(10 단위)
- 묶음 안의 요소는 묶음 테두리에서 20 이상 띄움
- `domyeon render` 뒤 `domyeon check` 의 `배치` 경고를 고침. 선은 렌더해야 판정됨
- `배치` 가 통과해도 렌더한 그림을 직접 확인. 좌표는 렌더해 보기 전에는 맞았다고 보고하지 않음
- 있는 원본의 내용을 파악할 때는 XML 을 읽지 말고 `domyeon text <묶음 폴더>` 로 확인
