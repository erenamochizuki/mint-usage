/* Offline-only bridge to the bundled Dubias SDK. No model or credentials here. */
import {loadDetector,generateChallenges} from './dubias/sdk.mjs';
import {fileURLToPath} from 'node:url';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const dir=fileURLToPath(new URL('./dubias/',import.meta.url));
async function run(){
 if(Number(process.versions.node.split('.')[0])<22)throw Error();
 const bytes=await readFile(dir+'shared_detector.bin');
 if(createHash('sha256').update(bytes).digest('hex')!=='3910a6041914fdcee18b55bbd7e210a1d59164087365d81e934023549a8b0a82')throw Error();
 const detector=await loadDetector({source:dir});
 const input=[];for await(const b of process.stdin)input.push(b);
 const request=JSON.parse(Buffer.concat(input).toString('utf8'));
 if(request.action==='challenges')return {questions:generateChallenges(3)};
 if(request.action!=='score')throw Error();
 let a=detector.analyze(request.samples);
 const rows=a.results.map(x=>({model:x.model,prob:x.probability}));
 return {decision:a.decision,used:a.used_outputs,calibrated:a.probability_status==='reference_calibrated',
         counts:a.diagnostics.map(x=>x.parsed_numbers),rows};
}
run().then(x=>process.stdout.write(JSON.stringify(x))).catch(()=>{process.exitCode=2});
