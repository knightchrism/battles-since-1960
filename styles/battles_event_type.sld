<?xml version="1.0" encoding="UTF-8"?>
<StyledLayerDescriptor version="1.0.0"
  xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc"
  xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.opengis.net/sld http://schemas.opengis.net/sld/1.0.0/StyledLayerDescriptor.xsd">
  <NamedLayer>
    <Name>battles_event_type</Name>
    <UserStyle>
      <Title>Battles since 1960 by event_type</Title>
      <FeatureTypeStyle>
        <Rule>
          <Name>battle</Name><Title>Battle</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>event_type</ogc:PropertyName><ogc:Literal>battle</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PointSymbolizer><Graphic><Mark><WellKnownName>circle</WellKnownName>
            <Fill><CssParameter name="fill">#d62728</CssParameter><CssParameter name="fill-opacity">0.85</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#222222</CssParameter><CssParameter name="stroke-width">0.6</CssParameter></Stroke>
          </Mark><Size>8</Size></Graphic></PointSymbolizer>
        </Rule>
        <Rule>
          <Name>siege</Name><Title>Siege</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>event_type</ogc:PropertyName><ogc:Literal>siege</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PointSymbolizer><Graphic><Mark><WellKnownName>star</WellKnownName>
            <Fill><CssParameter name="fill">#9467bd</CssParameter><CssParameter name="fill-opacity">0.85</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#222222</CssParameter><CssParameter name="stroke-width">0.6</CssParameter></Stroke>
          </Mark><Size>11</Size></Graphic></PointSymbolizer>
        </Rule>
        <Rule>
          <Name>offensive</Name><Title>Offensive</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>event_type</ogc:PropertyName><ogc:Literal>offensive</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PointSymbolizer><Graphic><Mark><WellKnownName>triangle</WellKnownName>
            <Fill><CssParameter name="fill">#ff7f0e</CssParameter><CssParameter name="fill-opacity">0.85</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#222222</CssParameter><CssParameter name="stroke-width">0.6</CssParameter></Stroke>
          </Mark><Size>10</Size></Graphic></PointSymbolizer>
        </Rule>
        <Rule>
          <Name>operation</Name><Title>Operation</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>event_type</ogc:PropertyName><ogc:Literal>operation</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PointSymbolizer><Graphic><Mark><WellKnownName>square</WellKnownName>
            <Fill><CssParameter name="fill">#1f77b4</CssParameter><CssParameter name="fill-opacity">0.85</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#222222</CssParameter><CssParameter name="stroke-width">0.6</CssParameter></Stroke>
          </Mark><Size>7</Size></Graphic></PointSymbolizer>
        </Rule>
        <Rule>
          <Name>campaign</Name><Title>Campaign</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>event_type</ogc:PropertyName><ogc:Literal>campaign</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PointSymbolizer><Graphic><Mark><WellKnownName>cross</WellKnownName>
            <Fill><CssParameter name="fill">#2ca02c</CssParameter><CssParameter name="fill-opacity">0.85</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#222222</CssParameter><CssParameter name="stroke-width">0.6</CssParameter></Stroke>
          </Mark><Size>10</Size></Graphic></PointSymbolizer>
        </Rule>
        <Rule>
          <Name>other</Name><Title>Other</Title>
          <ElseFilter/>
          <PointSymbolizer><Graphic><Mark><WellKnownName>circle</WellKnownName>
            <Fill><CssParameter name="fill">#7f7f7f</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#222222</CssParameter><CssParameter name="stroke-width">0.5</CssParameter></Stroke>
          </Mark><Size>6</Size></Graphic></PointSymbolizer>
        </Rule>
      </FeatureTypeStyle>
    </UserStyle>
  </NamedLayer>
</StyledLayerDescriptor>
