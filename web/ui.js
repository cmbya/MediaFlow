Vue.createApp({
 data:()=>({tabs:['下载','媒体库','作者订阅'],tab:'下载',prefix:'',managed:false,key:sessionStorage.mf||'',signed:false,input:'',query:'',author:'',hours:12,busy:false,preview:null,msg:'',jobs:[],feeds:[],root:''}),
 computed:{
 active(){return this.jobs.filter(j=>['等待','下载中','解析中'].includes(j.status)).length},
 visible(){return (this.tab==='作者订阅'?this.feeds:this.jobs).filter(j=>(this.tab!=='媒体库'||j.status==='完成')&&[j.p,j.title,j.url,j.author].join(' ').toLowerCase().includes(this.query.toLowerCase()))}
 },
 methods:{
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
