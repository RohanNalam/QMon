"""Locally classify headlines in memory. No posts, account data, or text are saved."""
from pathlib import Path
import hashlib
import json
from urllib.request import urlopen

BASE='https://huggingface.co/Xenova/distilbert-base-uncased-finetuned-sst-2-english'
REV='0b6928efcb76139cae2c6881d49cda67fe119f42'
FILES={'config.json':'3c36342ef1f74de2797d667c68c6b7b988d0b87c',
       'tokenizer.json':'688882a79f44442ddc1f60d70334a7ff5df0fb47',
       'onnx/model_quantized.onnx':'79b45c7fd8c2673aa53615aba07caeb2de798f63a95a2393a365982429c94f7f'}
FOLDER=Path('cache/sst2')/REV


def files(download=False):
    for name,sha in FILES.items():
        path=FOLDER/name
        if not path.exists() and download:
            with urlopen(BASE+'/resolve/'+REV+'/'+name,timeout=120) as r:
                raw=r.read(80_000_000)
        else:
            raw=path.read_bytes()
        actual=(hashlib.sha256(raw).hexdigest() if len(sha)==64 else
                hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest())
        if actual!=sha:
            raise ValueError(f'Unexpected checksum {name}')
        if not path.exists():
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(raw)
    if json.loads((FOLDER/'config.json').read_bytes())['id2label']['1']!='POSITIVE':
        raise RuntimeError('Incorrect label mapping')


class Classifier:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        files()
        self.tok=Tokenizer.from_file(str(FOLDER/'tokenizer.json'))
        self.tok.enable_truncation(max_length=128)
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=1
        self.session=ort.InferenceSession(str(FOLDER/'onnx/model_quantized.onnx'),sess_options=opts,
                                          providers=['CPUExecutionProvider'])

    def score(self,text):
        import numpy as np
        ids=np.array([self.tok.encode(text).ids],dtype='int64')
        logits=self.session.run(None,{'input_ids':ids,'attention_mask':np.ones_like(ids)})[0][0]
        return float(np.tanh((logits[1]-logits[0])/2))


if __name__=='__main__':
    files(download=True)
    print('Verified local ONNX',REV,Classifier().session.get_providers())
