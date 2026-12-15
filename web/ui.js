Vue.createApp({
 data:()=>({tabs:['下载','媒体库','作者订阅','设置'],prefs:null,folder:'',cookieText:{},notice:{},tab:'下载',prefix:'',managed:false,key:sessionStorage.mf||'',signed:false,input:'',query:'',author:'',hours:12,busy:false,preview:null,msg:'',jobs:[],feeds:[],root:''}),
 computed:{
 active(){return this.jobs.filter(j=>['等待','下载中','解析中'].includes(j.status)).length},
 visible(){return (this.tab==='作者订阅'?this.feeds:this.jobs).filter(j=>(this.tab!=='媒体库'||j.status==='完成')&&[j.p,j.title,j.url,j.author].join(' ').toLowerCase().includes(this.query.toLowerCase()))}
 },
 methods:{
 chooseTab(t){
  this.tab=t;this.query='';this.msg='';this.prefix='';this.cookieText={};this.notice={}
  if(t==='设置')this.run(async()=>{this.prefs=await this.api('settings');this.folder=this.prefs.root})
 },
 saveFolder(){this.run(async()=>{const x=await this.api('settings/root',{path:this.folder});this.folder=this.prefs.root=x.root;this.msg='目录已保存，新启动的任务将使用此位置'})},
 async readFile(p,event){
  const el=event.target,file=el.files[0];if(!file)return
  try{if(file.size>512000)throw Error('文件过大');this.cookieText[p]=await file.text();this.notice[p]='已读取文件，请点击保存并启用'}
  catch(e){this.notice[p]=e.message}finally{el.value=''}
 },
 async cookie(p,enabled,mode){
  if(mode==='clear'&&!confirm('清除 '+p+' 的 Cookie？'))return
  this.busy=true;this.notice[p]=''
  try{
   const value=mode==='save'?this.cookieText[p]:''
   const state=await this.api('settings/cookie',{platform:p,enabled,value,clear:mode==='clear'})
   this.prefs.cookies[p]=state;this.cookieText[p]=''
   this.notice[p]=mode==='clear'?'已清除':enabled?'已启用，后续请求会尝试使用 Cookie':'已停用，仍保留加密内容'
  }catch(e){this.notice[p]=e.message}finally{this.busy=false}
 },
 async api(path,body,method){let r=await fetch('/api/'+path,{method:method||(body?'POST':'GET'),headers:{Authorization:'Bearer '+this.key,'Content-Type':'application/json'},body:JSON.stringify(body)});let x=await r.json();if(!r.ok)throw Error(x.detail||'请求失败');return x},
 showKey(x){this.managed=x.managed;this.prefix=location.origin+'/api/mcp/save?key='+encodeURIComponent(x.key)+'&url='},
 toggleKey(){if(this.prefix){this.prefix='';this.msg='';return}this.run(async()=>this.showKey(await this.api('shortcut')))},
 rotate(){if(confirm('旧 Key 将立即失效，确认重置？'))this.run(async()=>this.showKey(await this.api('shortcut/rotate',{})))},
 async copyKey(){
  try{await navigator.clipboard.writeText(this.prefix);this.msg='地址已复制'}
  catch{const el=this.$refs.prefix;el.focus();el.select();el.setSelectionRange(0,el.value.length);this.msg=document.execCommand('copy')?'地址已复制':'请长按选中的地址复制'}
 },
 async refresh(){Object.assign(this,await this.api('list'))},
 async login(){try{await this.refresh();this.signed=true;sessionStorage.mf=this.key;this.msg=''}catch(e){this.msg=e.message}},
 logout(){sessionStorage.removeItem('mf');location.reload()},
 async run(fn){this.busy=true;this.msg='';try{await fn();await this.refresh()}catch(e){this.msg=e.message}finally{this.busy=false}},
 inspect(){this.run(async()=>{this.preview=await this.api('preview',{url:this.input})})},
 add(){this.run(async()=>{let x=await this.api('v1/parse-and-download',{url:this.input});this.input='';this.preview=null;this.msg='任务编号 '+x.ids.join('、')+' · 已存在的链接会沿用原任务'})},
 subscribe(){this.run(async()=>{await this.api('feed',{url:this.author,hours:this.hours});this.author=''})},
 action(path,id){this.run(()=>this.api(path+'/'+id,{}))},
 remove(j){if(confirm('取消订阅？已下载的文件会保留。'))this.run(()=>this.api('feed/'+j.id,undefined,'DELETE'))}
 },
 mounted(){if(this.key)this.login();setInterval(()=>{if(this.signed&&!document.hidden)this.refresh().catch(e=>this.msg=e.message)},4000)}
}).mount('#app')
