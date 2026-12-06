"""Assinatura XMLDSig enveloped do elemento infDPS.

- Referência: URI="#<Id do infDPS>"; transforms enveloped-signature + C14N 1.0 (inclusiva).
- Signature com namespace default (sem prefixo "ds:"), pois a SEFIN rejeita prefixos
  de namespace na área de dados (RN_RECEPCAO_DPS, E1228).
- Algoritmo configurável (padrão RSA-SHA1/SHA1, adotado no ecossistema DF-e).
"""

from __future__ import annotations

import base64
import copy
import hashlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
from lxml import etree

DS_NS = "http://www.w3.org/2000/09/xmldsig#"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
ENVELOPED = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
XML_DECLARATION = b'<?xml version="1.0" encoding="UTF-8"?>'

ALGORITHMS = {
    "sha1": (
        "http://www.w3.org/2000/09/xmldsig#rsa-sha1",
        "http://www.w3.org/2000/09/xmldsig#sha1",
        hashlib.sha1,
        hashes.SHA1,
    ),
    "sha256": (
        "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
        "http://www.w3.org/2001/04/xmlenc#sha256",
        hashlib.sha256,
        hashes.SHA256,
    ),
}

_PARSER = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False, remove_blank_text=False)


def _c14n(el: etree._Element) -> bytes:
    # A C14N de subárvore "em contexto" do libxml2 emite xmlns="" espúrio em descendentes quando há
    # namespace default, gerando digest divergente do xmlsec/SEFIN (E0714). A cópia isolada carrega
    # os namespaces em escopo e produz a forma canônica correta (validado contra libxmlsec1).
    return etree.tostring(copy.deepcopy(el), method="c14n", exclusive=False, with_comments=False)


def _ds(parent: etree._Element | None, tag: str, text: str | None = None, **attrs: str) -> etree._Element:
    q = f"{{{DS_NS}}}{tag}"
    el = etree.Element(q, nsmap={None: DS_NS}) if parent is None else etree.SubElement(parent, q)
    for k, v in attrs.items():
        el.set(k, v)
    if text is not None:
        el.text = text
    return el


def sign_xml(
    xml: bytes,
    private_key: RSAPrivateKey,
    certificate: x509.Certificate,
    *,
    target_tag: str = "infDPS",
    algorithm: str = "sha1",
) -> bytes:
    sig_alg, dig_alg, hfun, chash = ALGORITHMS[algorithm]
    root = etree.fromstring(xml, _PARSER)
    target = next((e for e in root.iter() if etree.QName(e).localname == target_tag), None)
    if target is None or not target.get("Id"):
        raise ValueError(f"Elemento {target_tag} com atributo Id não encontrado.")
    ref_id = target.get("Id")

    digest = base64.b64encode(hfun(_c14n(target)).digest()).decode("ascii")

    signature = _ds(None, "Signature")
    signed_info = _ds(signature, "SignedInfo")
    _ds(signed_info, "CanonicalizationMethod", Algorithm=C14N)
    _ds(signed_info, "SignatureMethod", Algorithm=sig_alg)
    ref = _ds(signed_info, "Reference", URI=f"#{ref_id}")
    transforms = _ds(ref, "Transforms")
    _ds(transforms, "Transform", Algorithm=ENVELOPED)
    _ds(transforms, "Transform", Algorithm=C14N)
    _ds(ref, "DigestMethod", Algorithm=dig_alg)
    _ds(ref, "DigestValue", digest)
    sig_value = _ds(signature, "SignatureValue", "")
    key_info = _ds(signature, "KeyInfo")
    x509data = _ds(key_info, "X509Data")
    cert_b64 = base64.b64encode(certificate.public_bytes(serialization.Encoding.DER)).decode("ascii")
    _ds(x509data, "X509Certificate", cert_b64)

    # Signature é irmão seguinte do elemento assinado (DPS: infDPS + Signature).
    target.addnext(signature)
    signed_value = private_key.sign(_c14n(signed_info), padding.PKCS1v15(), chash())
    sig_value.text = base64.b64encode(signed_value).decode("ascii")
    # O documento é emitido já em forma canônica (C14N): elementos vazios expandidos (<X></X>) e
    # namespaces normalizados. O verificador da SEFIN não re-canonicaliza o SignedInfo como manda a
    # especificação e rejeita (E0714) a forma auto-fechada <X/>.
    return XML_DECLARATION + etree.tostring(root, method="c14n", exclusive=False, with_comments=False)


def verify_xml_signature(xml: bytes, *, target_tag: str = "infDPS") -> bool:
    """Verificação local (autoteste): recomputa digest e valida a assinatura RSA."""
    root = etree.fromstring(xml, _PARSER)
    sig = root.find(f".//{{{DS_NS}}}Signature")
    target = next((e for e in root.iter() if etree.QName(e).localname == target_tag), None)
    if sig is None or target is None:
        return False
    signed_info = sig.find(f"{{{DS_NS}}}SignedInfo")
    sig_method = signed_info.find(f"{{{DS_NS}}}SignatureMethod").get("Algorithm")
    alg = next(k for k, v in ALGORITHMS.items() if v[0] == sig_method)
    _, _, hfun, chash = ALGORITHMS[alg]
    ref = signed_info.find(f"{{{DS_NS}}}Reference")
    if ref.get("URI") != f"#{target.get('Id')}":
        return False
    # enveloped: a Signature não está dentro do alvo, então o C14N do alvo é direto.
    digest = base64.b64encode(hfun(_c14n(target)).digest()).decode("ascii")
    if digest != ref.find(f"{{{DS_NS}}}DigestValue").text:
        return False
    cert_der = base64.b64decode(sig.find(f".//{{{DS_NS}}}X509Certificate").text)
    pub = x509.load_der_x509_certificate(cert_der).public_key()
    assert isinstance(pub, RSAPublicKey)
    try:
        pub.verify(
            base64.b64decode(sig.find(f"{{{DS_NS}}}SignatureValue").text),
            _c14n(signed_info),
            padding.PKCS1v15(),
            chash(),
        )
    except Exception:
        return False
    return True
