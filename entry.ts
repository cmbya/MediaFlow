import { register, listAdapters } from '@/platforms/registry';
import { registerSigner } from '@/core/signers';
import { douyinAbogusSigner } from '@/platforms/douyin/abogus-signer';
import { douyinAdapter } from '@/platforms/douyin/adapter';
import { kuaishouAdapter } from '@/platforms/kuaishou/adapter';
import { instagramAdapter } from '@/platforms/instagram/adapter';
  register(douyinAdapter);
  registerSigner(douyinAbogusSigner);
  register(kuaishouAdapter);
  register(instagramAdapter);
import { parseUrl } from '@/services/parse.service';
const noop = () => {};
try {
 const { result } = await parseUrl((await Bun.stdin.text()).trim(), {
   channel:'http', signal:AbortSignal.timeout(18000),
   logger:{info:noop,warn:noop,error:noop},proxyUrl:process.env.MF_PROXY||undefined
 });
 console.log(JSON.stringify(result));
} catch(e) {
 console.log(JSON.stringify({error:e.code||'PARSE_FAILED'}));
 process.exitCode=1;
}
