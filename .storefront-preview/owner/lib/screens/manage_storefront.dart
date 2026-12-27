import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../services/api_service.dart';
import '../widgets/product_photo_picker.dart';
import 'shop_location_setup_screen.dart';
import 'storefront_reviews.dart';

class ManageStorefront extends StatefulWidget{
  const ManageStorefront({super.key});
  @override
  State<ManageStorefront> createState()=>_ManageStorefrontState();
}
class _ManageStorefrontState extends State<ManageStorefront>{
  final api=ApiService();
  static const path='/api/shops/my_shop/storefront/';
  static const fields={'name':'Shop name','category':'Category','description':'Description','address':'Public address','landmark':'Landmark','pincode':'PIN code','business_timezone':'Business timezone','closure_message':'Closure message'};
  final controllers={for(final key in fields.keys)key:TextEditingController()};
  Map<String,dynamic>? shop;
  Map<String,dynamic> week={};
  final files=<String,XFile>{};
  final previews=<String,Uint8List>{};
  final removed=<String>{};
  String? error;
  bool busy=false, closed=false;
  DateTime? until;
  @override
  void initState(){super.initState();load();}
  @override
  void dispose(){for(final c in controllers.values){c.dispose();}super.dispose();}
  void apply(Map<String,dynamic> data){
    shop=data;
    for(final key in controllers.keys){controllers[key]!.text=data[key]?.toString()??'';}
    closed=data['temporarily_closed']==true;
    until=DateTime.tryParse(data['closed_until']?.toString()??'')?.toLocal();
    week=Map.from(data['weekly_hours']??{});
    files.clear();previews.clear();removed.clear();error=null;
  }
  Future<void> load()async{
    try{final data=await api.get(path,forceRefresh:true);if(mounted)setState(()=>apply(data));}
    catch(e){if(mounted)setState(()=>error=e.toString());}
  }
  Future<void> pick(String key)async{
    try{
      final file=await pickProductPhoto(context, ImagePicker(), allowGallery: true, title: 'Storefront image');
      if(file==null)return;
      if(await file.length()>5*1024*1024)throw ApiException('Choose an image under 5 MB.');
      final bytes=await file.readAsBytes();
      if(mounted)setState((){files[key]=file;previews[key]=bytes;removed.remove(key);});
    }catch(e){notice(e.toString());}
  }
  void notice(String msg){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text(msg)));}
  Future<void> save()async{
    setState(()=>busy=true);
    try{
      final values=<String,dynamic>{for(final e in controllers.entries)if(e.value.text!=shop![e.key])e.key:e.value.text.trim(),
        'weekly_hours':week,'temporarily_closed':closed,'closed_until':closed?until?.toUtc().toIso8601String():null,for(final key in removed)key:null};
      final data=files.isEmpty?await api.patch(path,body:values):await api.postMultipart(path,fields:{'settings':jsonEncode(values)},files:{for(final e in files.entries)e.key:[e.value]});
      if(mounted){setState(()=>apply(data));notice('Storefront saved. Check change requests for approval status.');}
    }catch(e){notice(e.toString());}finally{if(mounted)setState(()=>busy=false);}
  }
  Widget image(String key,double height){
    if(previews[key]!=null)return Image.memory(previews[key]!,height:height,fit:BoxFit.cover);
    if(!removed.contains(key)&&shop?[key]!=null)return Image.network(shop![key],height:height,fit:BoxFit.cover,errorBuilder:(_,__,___)=>const Icon(Icons.broken_image_outlined));
    return SizedBox(height:height,child:const Center(child:Icon(Icons.storefront,size:44)));
  }
  Future<void> hours(String day,int end)async{
    final time=await showTimePicker(context:context,initialTime:TimeOfDay(hour:end==0?9:18,minute:0));
    if(time!=null)setState(()=>week[day][end]='${time.hour.toString().padLeft(2,'0')}:${time.minute.toString().padLeft(2,'0')}');
  }
  void preview()=>showDialog<void>(context:context,builder:(ctx)=>AlertDialog(title:const Text('Storefront preview'),content:SingleChildScrollView(child:Column(children:[
    image('cover_image',115),image('logo',64),Text(controllers['name']!.text,style:Theme.of(ctx).textTheme.titleLarge),
    Text(controllers['category']!.text),Text(controllers['description']!.text),Text(controllers['address']!.text),
    if(closed)Text(controllers['closure_message']!.text),
  ])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Close'))]));
  @override
  Widget build(BuildContext context)=>Scaffold(appBar:AppBar(title:const Text('Manage storefront')),body:shop==null?
    Center(child:error==null?const CircularProgressIndicator():TextButton(onPressed:load,child:Text('$error ? Retry'))):
    AbsorbPointer(absorbing:busy,child:Center(child:ConstrainedBox(constraints:const BoxConstraints(maxWidth:760),child:ListView(padding:const EdgeInsets.all(18),children:[
      for(final e in {'cover_image':'Cover banner','logo':'Shop logo'}.entries)Card(clipBehavior:Clip.antiAlias,child:Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
        image(e.key,e.key=='logo'?64:144),ListTile(title:Text(e.value),trailing:Wrap(children:[
          IconButton(tooltip:'Choose ${e.value}',onPressed:()=>pick(e.key),icon:const Icon(Icons.add_photo_alternate_outlined)),
          IconButton(tooltip:'Remove ${e.value}',onPressed:()=>setState((){removed.add(e.key);files.remove(e.key);previews.remove(e.key);}),icon:const Icon(Icons.delete_outline)),
        ])),
      ])),
      for(final e in fields.entries)if(e.key!='closure_message')Padding(padding:const EdgeInsets.symmetric(vertical:7),child:TextField(controller:controllers[e.key],maxLines:e.key=='description'?3:1,decoration:InputDecoration(labelText:e.value))),
      ListTile(leading:const Icon(Icons.map_outlined),title:const Text('Edit shop location'),onTap:()async{
        await Navigator.push(context,MaterialPageRoute(builder:(_)=>ShopLocationSetupScreen(shop:shop)));
        if(mounted)await load();
      }),
      Text('Weekly hours',style:Theme.of(context).textTheme.titleLarge),
      for(final day in ['mon','tue','wed','thu','fri','sat','sun'])Wrap(crossAxisAlignment:WrapCrossAlignment.center,children:[
        Checkbox(value:week.containsKey(day),onChanged:(v)=>setState((){if(v==true){week[day]=['09:00','18:00'];}else{week.remove(day);}})),Text(day.toUpperCase()),
        if(week.containsKey(day))for(int end=0;end<2;end++)TextButton(onPressed:()=>hours(day,end),child:Text(week[day][end])),
      ]),
      SwitchListTile(title:const Text('Temporarily closed'),value:closed,onChanged:(v)=>setState(()=>closed=v)),
      if(closed)...[TextField(controller:controllers['closure_message'],decoration:const InputDecoration(labelText:'Closure message')),
        ListTile(title:Text(until==null?'Closed until reopened':'Reopens ${until!.toLocal().toString().split(' ').first}'),trailing:IconButton(icon:const Icon(Icons.clear),onPressed:()=>setState(()=>until=null)),onTap:()async{final d=await showDatePicker(context:context,firstDate:DateTime.now(),lastDate:DateTime.now().add(const Duration(days:730)));if(d!=null)setState(()=>until=d);})],
      for(final change in shop!['change_requests'])ListTile(title:Text('Change request ? ${change['status']}'),subtitle:Text([...(change['changes'] as Map).keys,change['reason']].where((v)=>v!='').join(' ? '))),
      Wrap(spacing:12,children:[OutlinedButton(onPressed:preview,child:const Text('Preview storefront')),FilledButton(onPressed:save,child:Text(busy?'Saving?':'Save changes'))]),
      const Divider(),ListTile(title:const Text('Manage offers'),trailing:const Icon(Icons.chevron_right),onTap:()=>Navigator.pushNamed(context,'/feed_management')),
      ListTile(title:const Text('Customer reviews'),trailing:const Icon(Icons.chevron_right),onTap:()=>Navigator.push(context,MaterialPageRoute(builder:(_)=>const StorefrontReviews()))),
    ])))));
}
